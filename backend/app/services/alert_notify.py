from __future__ import annotations

import logging
import re
import smtplib
import ssl
from datetime import datetime, timezone
from email.message import EmailMessage
from typing import Any

from sqlalchemy import func, select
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

LEVEL_LABELS = {
    "P1": "紧急",
    "P2": "关注",
    "P3": "恢复",
}

STATE_KEY_SCHEDULE = "schedule_trigger_failed"
STATE_KEY_PAIRING = "pairing_backlog"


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


def build_alert_message(
    *,
    level: str,
    category: str,
    summary: str,
    facts: dict[str, str],
    actions: list[str],
    event: str,
    job_id: str | None = None,
) -> tuple[str, str]:
    level_key = (level or "P1").upper()
    level_label = LEVEL_LABELS.get(level_key, level_key)
    short_job = ""
    if job_id:
        short_job = job_id if len(job_id) <= 24 else f"{job_id[:20]}…"
    subject_bits = [f"[Print-Platform][{level_key}]", category]
    if short_job:
        subject_bits.append(f"· {short_job}")
    subject = " ".join(subject_bits)

    lines = [
        f"【级别】{level_key} {level_label} | 【类别】{category}",
        "【系统】瑞智核芯·通用文档比对平台（Print-Platform）",
        "",
        f"摘要：{summary}",
        "",
        "关键信息",
    ]
    for key, value in facts.items():
        if value is None or value == "":
            continue
        lines.append(f"- {key}：{value}")
    lines.append("")
    lines.append("建议处理")
    for index, action in enumerate(actions, start=1):
        lines.append(f"{index}. {action}")
    lines.append("")
    stamp = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
    trace = f"追踪：event={event}"
    if job_id:
        trace += f"；job_id={job_id}"
    trace += f"；occurred_at={stamp}"
    lines.append(trace)
    return subject, "\n".join(lines)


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
    waiting_pair: int = 0,
    consistent_policies: int | None = None,
    inconsistent_policies: int | None = None,
) -> tuple[str, str]:
    tags: list[str] = []
    if include_errors:
        tags.append("失败/中断")
    if include_blockers:
        tags.append("核心字段不一致")
    category = "、".join(tags) if tags else "批量任务告警"
    summary_parts: list[str] = []
    if include_errors:
        summary_parts.append("任务结束存在失败或中断合同")
    if include_blockers:
        summary_parts.append(f"检出核心字段不一致（致命差异）电子保单 {len(blocker_policies)} 份")
    summary = "；".join(summary_parts) + "（批量报告仅关注核心字段，核心字段全部一致即判定保单一致）。"
    facts: dict[str, str] = {
        "任务 ID": job_id,
        "状态": status,
        "判定口径": "仅关注核心字段（核心字段全一致即判定保单一致）",
        "成功 / 失败 / 中断 / 跳过": f"{success} / {failed} / {interrupted} / {skipped}",
    }
    if consistent_policies is not None or inconsistent_policies is not None:
        facts["核心字段一致 / 不一致"] = f"{consistent_policies or 0} / {inconsistent_policies or 0}"
    if waiting_pair:
        facts["待配对（WAITING_PAIR）"] = str(waiting_pair)
    if include_blockers and blocker_policies:
        preview = blocker_policies[:20]
        listed = "、".join(preview)
        if len(blocker_policies) > 20:
            listed += f"（另有 {len(blocker_policies) - 20} 份）"
        facts["核心字段不一致保单号"] = listed
    actions = [
        "打开工作台「批量任务」查看批量处理报告 JSON 与执行明细",
        "必要时对失败/中断项执行「断点续跑 / 重试失败项」",
    ]
    if include_blockers:
        actions.append("核对核心字段不一致保单明细，确认是否豁免或退回上游修复")
    return build_alert_message(
        level="P1",
        category=f"批量告警（{category}）",
        summary=summary,
        facts=facts,
        actions=actions,
        event="batch_job",
        job_id=job_id,
    )


def _smtp_from_row(row: WorkbenchSettingsRow) -> dict[str, Any]:
    raw = row.alerts_json if isinstance(row.alerts_json, dict) else {}
    merged = {**DEFAULT_ALERTS, **raw}
    threshold = merged.get("pairingWaitingThreshold", 10)
    try:
        threshold_int = int(threshold)
    except (TypeError, ValueError):
        threshold_int = 10
    return {
        "enabled": bool(merged.get("enabled")),
        "smtpHost": str(merged.get("smtpHost") or ""),
        "smtpPort": int(merged.get("smtpPort") or 465),
        "smtpUseTls": bool(merged.get("smtpUseTls", True)),
        "smtpUsername": str(merged.get("smtpUsername") or ""),
        "smtpPassword": str(merged.get("smtpPassword") or ""),
        "smtpFrom": "",
        "recipients": [str(item) for item in (merged.get("recipients") or []) if str(item).strip()],
        "pairingWaitingThreshold": max(1, min(1000, threshold_int)),
        "events": {
            "batchJobErrors": True,
            "batchBlocker": True,
            "scheduleTriggerFailed": True,
        },
        "alertState": merged.get("alertState") if isinstance(merged.get("alertState"), dict) else {},
    }


def _alert_state(row: WorkbenchSettingsRow) -> dict[str, Any]:
    raw = row.alerts_json if isinstance(row.alerts_json, dict) else {}
    state = raw.get("alertState")
    return dict(state) if isinstance(state, dict) else {}


def _save_alert_state(row: WorkbenchSettingsRow, state: dict[str, Any]) -> None:
    raw = row.alerts_json if isinstance(row.alerts_json, dict) else dict(DEFAULT_ALERTS)
    next_raw = {**DEFAULT_ALERTS, **raw}
    next_raw["alertState"] = state
    row.alerts_json = next_raw


def _job_state_key(job_id: str) -> str:
    return f"job:{job_id}"


def _count_waiting_pair(session: Session) -> int:
    value = session.scalar(
        select(func.count())
        .select_from(BatchJobItemRow)
        .where(BatchJobItemRow.pairing_state == "WAITING_PAIR")
    )
    return int(value or 0)


def _dispatch_alert(
    session: Session,
    row: WorkbenchSettingsRow,
    cfg: dict[str, Any],
    *,
    level: str,
    category: str,
    summary: str,
    facts: dict[str, str],
    actions: list[str],
    event: str,
    job_id: str | None = None,
    commit: bool = False,
) -> bool:
    subject, body = build_alert_message(
        level=level,
        category=category,
        summary=summary,
        facts=facts,
        actions=actions,
        event=event,
        job_id=job_id,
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
            message=f"已发送 {level} · {category}"[:500],
            event=event,
            level=level,
            category=category,
            job_id=job_id,
            subject=subject,
        )
        try:
            from app.services.audit_logs import record_audit_log

            record_audit_log(
                session,
                operator="system-alert",
                action="ALERT_EMAIL",
                target_type="alert",
                target_id=job_id or event,
                detail={
                    "ok": True,
                    "level": level,
                    "category": category,
                    "event": event,
                    "subject": subject[:300],
                },
            )
        except Exception:  # noqa: BLE001
            logger.warning("alert audit log skipped", exc_info=True)
        if commit:
            session.commit()
        else:
            session.flush()
        return True
    except Exception as exc:  # noqa: BLE001
        logger.warning("alert email failed (%s): %s", event, exc)
        try:
            record_alert_result(
                session,
                row,
                ok=False,
                message=str(exc)[:500],
                event=event,
                level=level,
                category=category,
                job_id=job_id,
                subject=subject,
            )
            try:
                from app.services.audit_logs import record_audit_log

                record_audit_log(
                    session,
                    operator="system-alert",
                    action="ALERT_EMAIL",
                    target_type="alert",
                    target_id=job_id or event,
                    detail={
                        "ok": False,
                        "level": level,
                        "category": category,
                        "event": event,
                        "error": str(exc)[:300],
                    },
                )
            except Exception:  # noqa: BLE001
                pass
            if commit:
                session.commit()
            else:
                session.flush()
        except Exception:  # noqa: BLE001
            if commit:
                session.rollback()
        return False


def send_test_email(session: Session, settings: Settings) -> dict:
    row = ensure_settings(session, settings)
    cfg = _smtp_from_row(row)
    try:
        mail_from = resolve_mail_from(username=cfg["smtpUsername"])
        subject, body = build_alert_message(
            level="P3",
            category="告警邮件测试",
            summary="这是一封连通性测试邮件，不代表真实业务告警。",
            facts={
                "自动告警开关": "开启" if cfg["enabled"] else "关闭",
                "待配对积压阈值": str(cfg["pairingWaitingThreshold"]),
                "覆盖场景": "P1 失败/中断/致命/扫描失败/定时未启动；P2 待配对积压；P3 恢复通知",
            },
            actions=[
                "确认收件箱可见本邮件后，在设置页开启「自动告警」",
                "核对 SMTP 与值班收件人名单",
            ],
            event="test",
        )
        send_smtp_mail(
            host=cfg["smtpHost"],
            port=cfg["smtpPort"],
            use_tls=cfg["smtpUseTls"],
            username=cfg["smtpUsername"],
            password=cfg["smtpPassword"],
            mail_from=mail_from,
            recipients=cfg["recipients"],
            subject="[Print-Platform] 告警邮件测试",
            body=body,
        )
        record_alert_result(
            session,
            row,
            ok=True,
            message="测试邮件已发送",
            event="test",
            level="P3",
            category="告警邮件测试",
            subject=subject,
        )
        try:
            from app.services.audit_logs import record_audit_log

            record_audit_log(
                session,
                operator="system-alert",
                action="ALERT_EMAIL",
                target_type="alert",
                target_id="test",
                detail={"ok": True, "event": "test", "subject": subject[:300]},
            )
        except Exception:  # noqa: BLE001
            pass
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
    sent = _dispatch_alert(
        session,
        row,
        cfg,
        level="P1",
        category="定时批量未能启动",
        summary="定时调度已触发，但批量任务未能启动。",
        facts={"原因": (reason or "未知")[:500]},
        actions=[
            "检查青云对象存储配置（含 S3_BUCKET 等环境变量）",
            "打开工作台「设置」确认定时开关与扫描前缀",
            "对象存储恢复后关注是否收到 P3 恢复通知",
        ],
        event="schedule_trigger_failed",
        commit=True,
    )
    if sent:
        state = _alert_state(row)
        state[STATE_KEY_SCHEDULE] = {
            "level": "P1",
            "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "reason": (reason or "")[:300],
        }
        _save_alert_state(row, state)
        session.commit()


def notify_schedule_recovered(session: Session, settings: Settings, *, job_id: str | None = None) -> None:
    row = ensure_settings(session, settings)
    cfg = _smtp_from_row(row)
    if not cfg["enabled"]:
        return
    state = _alert_state(row)
    if STATE_KEY_SCHEDULE not in state:
        return
    facts = {"说明": "定时调度已成功发起批量任务"}
    if job_id:
        facts["任务 ID"] = job_id
    sent = _dispatch_alert(
        session,
        row,
        cfg,
        level="P3",
        category="定时批量已恢复",
        summary="先前「定时未能启动」条件已解除，调度已成功开跑。",
        facts=facts,
        actions=["可在「批量任务」确认本轮任务进度与结果"],
        event="schedule_recovered",
        job_id=job_id,
        commit=False,
    )
    if sent:
        state.pop(STATE_KEY_SCHEDULE, None)
        _save_alert_state(row, state)
        session.flush()


def notify_batch_scan_failed(session: Session, settings: Settings, job: BatchJobRow) -> None:
    row = ensure_settings(session, settings)
    cfg = _smtp_from_row(row)
    if not cfg["enabled"]:
        return
    reason = (job.error_summary or "扫描阶段异常")[:500]
    sent = _dispatch_alert(
        session,
        row,
        cfg,
        level="P1",
        category="批量扫描失败",
        summary="批量任务在扫描/配对阶段失败，未能进入合同比对。",
        facts={
            "任务 ID": job.id,
            "状态": str(job.status),
            "触发方式": str(job.trigger or ""),
            "原因": reason,
        },
        actions=[
            "检查对象存储连通性与扫描前缀",
            "检查旧合同本地目录或双端对象存储前缀",
            "打开「批量任务」查看扫描事件明细后重试",
        ],
        event="batch_scan_failed",
        job_id=job.id,
        commit=False,
    )
    if sent:
        state = _alert_state(row)
        state[_job_state_key(job.id)] = {
            "level": "P1",
            "kinds": ["scan_failed"],
            "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
        _save_alert_state(row, state)
        session.flush()


def notify_jobs_interrupted(
    session: Session,
    settings: Settings,
    jobs: list[BatchJobRow],
) -> None:
    if not jobs:
        return
    row = ensure_settings(session, settings)
    cfg = _smtp_from_row(row)
    if not cfg["enabled"]:
        return
    preview = [job.id for job in jobs[:20]]
    listed = "、".join(preview)
    if len(jobs) > 20:
        listed += f"（另有 {len(jobs) - 20} 个）"
    sent = _dispatch_alert(
        session,
        row,
        cfg,
        level="P1",
        category="服务重启导致任务中断",
        summary=f"服务重启时仍有 {len(jobs)} 个批量任务未完成，已标为中断。",
        facts={
            "中断任务数": str(len(jobs)),
            "任务 ID": listed,
        },
        actions=[
            "打开「批量任务」对中断任务执行「断点续跑」",
            "确认续跑完成后关注是否收到 P3 恢复通知",
        ],
        event="batch_interrupted_recover",
        job_id=preview[0] if preview else None,
        commit=False,
    )
    if sent:
        state = _alert_state(row)
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        for job in jobs:
            state[_job_state_key(job.id)] = {
                "level": "P1",
                "kinds": ["interrupted"],
                "at": now,
            }
        _save_alert_state(row, state)
        session.flush()


def _maybe_notify_pairing_backlog(
    session: Session,
    row: WorkbenchSettingsRow,
    cfg: dict[str, Any],
    *,
    job: BatchJobRow,
    job_waiting: int,
) -> None:
    threshold = int(cfg["pairingWaitingThreshold"])
    global_waiting = _count_waiting_pair(session)
    state = _alert_state(row)
    open_pairing = state.get(STATE_KEY_PAIRING)

    if global_waiting >= threshold:
        if open_pairing and int(open_pairing.get("count") or 0) >= threshold:
            # 已在告警中，避免每次跑批重复刷屏；仅当数量明显上升时再提醒
            prev = int(open_pairing.get("count") or 0)
            if global_waiting < prev + max(5, threshold // 2):
                return
        sent = _dispatch_alert(
            session,
            row,
            cfg,
            level="P2",
            category="待配对合同积压",
            summary=f"当前待配对合同 {global_waiting} 份，已达到或超过阈值 {threshold}。",
            facts={
                "全局待配对": str(global_waiting),
                "本批待配对": str(job_waiting),
                "积压阈值": str(threshold),
                "关联任务": job.id,
            },
            actions=[
                "核对上游是否已投递对侧 PDF（新合同对象存储 / 旧合同目录）",
                "补齐后手动或定时跑批，系统会跨批补齐并标记已重配",
            ],
            event="pairing_backlog",
            job_id=job.id,
            commit=False,
        )
        if sent:
            state[STATE_KEY_PAIRING] = {
                "level": "P2",
                "count": global_waiting,
                "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            }
            _save_alert_state(row, state)
            session.flush()
        return

    if open_pairing:
        sent = _dispatch_alert(
            session,
            row,
            cfg,
            level="P3",
            category="待配对积压已缓解",
            summary=f"待配对合同已回落到阈值以下（当前 {global_waiting}，阈值 {threshold}）。",
            facts={
                "全局待配对": str(global_waiting),
                "积压阈值": str(threshold),
                "关联任务": job.id,
            },
            actions=["可在「批量任务」确认近期补齐配对情况"],
            event="pairing_backlog_resolved",
            job_id=job.id,
            commit=False,
        )
        if sent:
            state.pop(STATE_KEY_PAIRING, None)
            _save_alert_state(row, state)
            session.flush()


def notify_batch_job_finished(
    session: Session,
    settings: Settings,
    job: BatchJobRow,
    items: list[BatchJobItemRow],
    *,
    batch_report: dict[str, Any] | None = None,
) -> None:
    row = ensure_settings(session, settings)
    cfg = _smtp_from_row(row)
    if not cfg["enabled"]:
        return

    from app.services.batch_report import build_batch_report

    report = batch_report or build_batch_report(session, job, items=items, settings=settings)
    report_summary = report.get("summary") if isinstance(report.get("summary"), dict) else {}
    report_policies = report.get("policies") if isinstance(report.get("policies"), list) else []

    interrupted = int(getattr(job, "interrupted_items", 0) or 0)
    skipped = int(getattr(job, "skipped_items", 0) or 0)
    failed = int(job.failed_items or 0)
    success = int(job.success_items or 0)
    has_errors = bool(failed or interrupted)
    # 批量处理报告仅关注核心字段：仅核心字段存在未豁免差异的保单计入不一致告警清单
    blocker_policies = sorted(
        {
            str(p.get("policyNo") or "")
            for p in report_policies
            if isinstance(p, dict) and p.get("verdict") == "INCONSISTENT" and p.get("policyNo")
        }
    )
    consistent_count = int(report_summary.get("consistentPolicies") or 0)
    inconsistent_count = int(report_summary.get("inconsistentPolicies") or 0)
    waiting_pair = sum(
        1
        for item in items
        if (getattr(item, "pairing_state", None) or "") == "WAITING_PAIR"
    )
    include_errors = cfg["events"]["batchJobErrors"] and has_errors
    include_blockers = cfg["events"]["batchBlocker"] and bool(blocker_policies)
    state = _alert_state(row)
    job_key = _job_state_key(job.id)

    if include_errors or include_blockers:
        subject, body = build_job_alert_message(
            job_id=job.id,
            status=str(job.status),
            success=success,
            failed=failed,
            interrupted=interrupted,
            skipped=skipped,
            blocker_policies=blocker_policies,
            include_errors=include_errors,
            include_blockers=include_blockers,
            waiting_pair=waiting_pair,
            consistent_policies=consistent_count,
            inconsistent_policies=inconsistent_count,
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
            kinds = []
            if include_errors:
                kinds.append("errors")
            if include_blockers:
                kinds.append("blocker")
            record_alert_result(
                session,
                row,
                ok=True,
                message=f"已发送批量告警（任务 {job.id}）",
                event="batch_job",
                level="P1",
                category="批量任务告警",
                job_id=job.id,
                subject=subject,
            )
            try:
                from app.services.audit_logs import record_audit_log

                record_audit_log(
                    session,
                    operator="system-alert",
                    action="ALERT_EMAIL",
                    target_type="alert",
                    target_id=job.id,
                    detail={
                        "ok": True,
                        "level": "P1",
                        "event": "batch_job",
                        "subject": subject[:300],
                        "kinds": kinds,
                    },
                )
            except Exception:  # noqa: BLE001
                pass
            state[job_key] = {
                "level": "P1",
                "kinds": kinds,
                "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            }
            _save_alert_state(row, state)
            session.flush()
        except Exception as exc:  # noqa: BLE001
            logger.warning("batch alert email failed: %s", exc)
            try:
                record_alert_result(
                    session,
                    row,
                    ok=False,
                    message=str(exc)[:500],
                    event="batch_job",
                    level="P1",
                    category="批量任务告警",
                    job_id=job.id,
                )
                session.flush()
            except Exception:  # noqa: BLE001
                pass
    elif job_key in state and not has_errors and not blocker_policies:
        # P3：先前对该任务开通过告警，本轮收尾已无失败/中断/核心字段不一致
        sent = _dispatch_alert(
            session,
            row,
            cfg,
            level="P3",
            category="批量任务已恢复",
            summary="该任务先前告警条件已解除：当前无失败、中断与核心字段不一致保单。",
            facts={
                "任务 ID": job.id,
                "状态": str(job.status),
                "判定口径": "仅关注核心字段（核心字段全一致即判定保单一致）",
                "成功 / 失败 / 中断 / 跳过": f"{success} / {failed} / {interrupted} / {skipped}",
                "核心字段一致 / 不一致": f"{consistent_count} / {inconsistent_count}",
            },
            actions=["可在「批量任务」与「验收台账」复核本轮结果"],
            event="batch_job_resolved",
            job_id=job.id,
            commit=False,
        )
        if sent:
            state = _alert_state(row)
            state.pop(job_key, None)
            _save_alert_state(row, state)
            session.flush()

    _maybe_notify_pairing_backlog(
        session, row, cfg, job=job, job_waiting=waiting_pair
    )

    # 定时开跑成功后，解除「定时未能启动」开告警
    if str(job.trigger or "").upper() == "SCHEDULE":
        notify_schedule_recovered(session, settings, job_id=job.id)
