from __future__ import annotations

import logging
import re
import smtplib
import ssl
from datetime import datetime, timezone
from email.message import EmailMessage
from typing import Any

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models.batch import BatchJobItemRow, BatchJobRow
from app.models.workbench_settings import WorkbenchSettingsRow
from app.services.records import ApiError
from app.services.workbench_settings import (
    DEFAULT_ALERTS,
    ensure_settings,
    public_alerts,
    record_alert_result,
)

logger = logging.getLogger(__name__)

_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def validate_email(value: str) -> str:
    cleaned = (value or "").strip()
    if not cleaned or len(cleaned) > 200 or not _EMAIL.match(cleaned):
        raise ApiError(400, "validation_error", f"邮箱不合法：{value}")
    return cleaned


def resolve_mail_from(*, username: str, mail_from: str = "") -> str:
    """发件人由系统决定：优先 SMTP 账号（须为邮箱），不再要求用户单独填写。"""
    for candidate in (username, mail_from):
        value = (candidate or "").strip()
        if value and _EMAIL.match(value):
            return value
    raise ApiError(400, "validation_error", "SMTP 账号须为可用的发件邮箱")


def send_smtp_mail(
    *,
    host: str,
    port: int,
    use_tls: bool,
    username: str,
    password: str,
    mail_from: str,
    recipients: list[str],
    subject: str,
    body: str,
) -> None:
    if not host.strip():
        raise ApiError(400, "validation_error", "请填写 SMTP 主机")
    if not recipients:
        raise ApiError(400, "validation_error", "请至少添加一个收件人")
    resolved_from = resolve_mail_from(username=username, mail_from=mail_from)

    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = resolved_from
    message["To"] = ", ".join(recipients)
    message.set_content(body)

    raw = message.as_bytes()
    context = ssl.create_default_context()
    if port == 465:
        with smtplib.SMTP_SSL(host.strip(), port, context=context, timeout=30) as server:
            if username:
                server.login(username, password)
            server.sendmail(resolved_from, recipients, raw)
        return

    with smtplib.SMTP(host.strip(), port, timeout=30) as server:
        if use_tls:
            server.starttls(context=context)
        if username:
            server.login(username, password)
        server.sendmail(resolved_from, recipients, raw)


def build_job_alert_message(
    *,
    job_id: str,
    status: str,
    success: int,
    failed: int,
    interrupted: int,
    skipped: int,
    blocker_policies: list[str],
    include_errors: bool,
    include_blockers: bool,
) -> tuple[str, str]:
    tags: list[str] = []
    if include_errors:
        tags.append("失败/中断")
    if include_blockers:
        tags.append("致命差异")
    subject = f"[Print-Platform] 批量告警（{'、'.join(tags) or '任务'}）{job_id}"
    lines = [
        "Print-Platform 批量任务告警",
        "",
        f"任务 ID：{job_id}",
        f"状态：{status}",
        f"成功 {success}，失败 {failed}，中断 {interrupted}，跳过 {skipped}",
        "",
    ]
    if include_errors:
        lines.append("事件：批量任务结束且存在失败或中断。")
        lines.append("请打开工作台「批量任务」查看明细。")
        lines.append("")
    if include_blockers:
        lines.append(f"事件：出现致命（严禁上线）合同 {len(blocker_policies)} 份。")
        preview = blocker_policies[:20]
        if preview:
            lines.append("合同号：")
            lines.extend(f"- {item}" for item in preview)
            if len(blocker_policies) > 20:
                lines.append(f"- …另有 {len(blocker_policies) - 20} 份")
        lines.append("")
    lines.append(f"时间：{datetime.now(timezone.utc).astimezone().isoformat(timespec='seconds')}")
    return subject, "\n".join(lines)


def _smtp_from_row(row: WorkbenchSettingsRow) -> dict[str, Any]:
    raw = row.alerts_json if isinstance(row.alerts_json, dict) else {}
    merged = {**DEFAULT_ALERTS, **raw}
    return {
        "enabled": bool(merged.get("enabled")),
        "smtpHost": str(merged.get("smtpHost") or ""),
        "smtpPort": int(merged.get("smtpPort") or 465),
        "smtpUseTls": bool(merged.get("smtpUseTls", True)),
        "smtpUsername": str(merged.get("smtpUsername") or ""),
        "smtpPassword": str(merged.get("smtpPassword") or ""),
        "smtpFrom": "",
        "recipients": [str(item) for item in (merged.get("recipients") or []) if str(item).strip()],
        # 重要事件由系统固定识别，不开放关闭
        "events": {
            "batchJobErrors": True,
            "batchBlocker": True,
            "scheduleTriggerFailed": True,
        },
    }


def send_test_email(session: Session, settings: Settings) -> dict:
    row = ensure_settings(session, settings)
    cfg = _smtp_from_row(row)
    try:
        mail_from = resolve_mail_from(username=cfg["smtpUsername"])
        send_smtp_mail(
            host=cfg["smtpHost"],
            port=cfg["smtpPort"],
            use_tls=cfg["smtpUseTls"],
            username=cfg["smtpUsername"],
            password=cfg["smtpPassword"],
            mail_from=mail_from,
            recipients=cfg["recipients"],
            subject="[Print-Platform] 告警邮件测试",
            body=(
                "这是一封来自 Print-Platform 的测试邮件。\n"
                "告警开启后，系统会在识别到批量失败/中断、致命差异合同、"
                "或定时未能启动时自动推送给收件人。\n"
            ),
        )
        record_alert_result(session, row, ok=True, message="测试邮件已发送", event="test")
        session.flush()
        return {"ok": True, "alerts": public_alerts(row)}
    except ApiError as exc:
        record_alert_result(session, row, ok=False, message=str(exc.message), event="test")
        session.flush()
        raise
    except Exception as exc:  # noqa: BLE001
        record_alert_result(session, row, ok=False, message=str(exc)[:500], event="test")
        session.flush()
        raise ApiError(502, "smtp_error", f"发送失败：{exc}") from exc


def notify_schedule_trigger_failed(session: Session, settings: Settings, reason: str) -> None:
    row = ensure_settings(session, settings)
    cfg = _smtp_from_row(row)
    if not cfg["enabled"] or not cfg["events"]["scheduleTriggerFailed"]:
        return
    try:
        send_smtp_mail(
            host=cfg["smtpHost"],
            port=cfg["smtpPort"],
            use_tls=cfg["smtpUseTls"],
            username=cfg["smtpUsername"],
            password=cfg["smtpPassword"],
            mail_from=resolve_mail_from(username=cfg["smtpUsername"]),
            recipients=cfg["recipients"],
            subject="[Print-Platform] 定时批量未能启动",
            body=(
                "Print-Platform 定时调度已触发，但批量任务未能启动。\n\n"
                f"原因：{reason}\n\n"
                "请检查青云 S3 配置与工作台「设置」。\n"
            ),
        )
        record_alert_result(
            session, row, ok=True, message="已发送定时启动失败告警", event="schedule_trigger_failed"
        )
        session.commit()
    except Exception as exc:  # noqa: BLE001
        logger.warning("schedule alert email failed: %s", exc)
        try:
            record_alert_result(session, row, ok=False, message=str(exc)[:500], event="schedule_trigger_failed")
            session.commit()
        except Exception:  # noqa: BLE001
            session.rollback()


def notify_batch_job_finished(
    session: Session,
    settings: Settings,
    job: BatchJobRow,
    items: list[BatchJobItemRow],
) -> None:
    row = ensure_settings(session, settings)
    cfg = _smtp_from_row(row)
    if not cfg["enabled"]:
        return

    interrupted = int(getattr(job, "interrupted_items", 0) or 0)
    skipped = int(getattr(job, "skipped_items", 0) or 0)
    has_errors = bool(int(job.failed_items or 0) or interrupted)
    blocker_policies = sorted(
        {
            str(item.policy_no)
            for item in items
            if (getattr(item, "severity", None) or "") == "blocker" and item.policy_no
        }
    )
    include_errors = cfg["events"]["batchJobErrors"] and has_errors
    include_blockers = cfg["events"]["batchBlocker"] and bool(blocker_policies)
    if not include_errors and not include_blockers:
        return

    subject, body = build_job_alert_message(
        job_id=job.id,
        status=str(job.status),
        success=int(job.success_items or 0),
        failed=int(job.failed_items or 0),
        interrupted=interrupted,
        skipped=skipped,
        blocker_policies=blocker_policies,
        include_errors=include_errors,
        include_blockers=include_blockers,
    )
    try:
        send_smtp_mail(
            host=cfg["smtpHost"],
            port=cfg["smtpPort"],
            use_tls=cfg["smtpUseTls"],
            username=cfg["smtpUsername"],
            password=cfg["smtpPassword"],
            mail_from=resolve_mail_from(username=cfg["smtpUsername"]),
            recipients=cfg["recipients"],
            subject=subject,
            body=body,
        )
        record_alert_result(
            session,
            row,
            ok=True,
            message=f"已发送批量告警（任务 {job.id}）",
            event="batch_job",
        )
        session.flush()
    except Exception as exc:  # noqa: BLE001
        logger.warning("batch alert email failed: %s", exc)
        try:
            record_alert_result(
                session, row, ok=False, message=str(exc)[:500], event="batch_job"
            )
            session.flush()
        except Exception:  # noqa: BLE001
            pass
