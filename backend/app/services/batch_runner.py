from __future__ import annotations

import hashlib
import logging
import re
import secrets
import threading
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.models.batch import EXEC_VERSION, RULES_VERSION, BatchJobItemRow, BatchJobRow
from app.services.batch_audit import (
    add_event,
    public_status,
    refresh_job_counts,
    summarize_counts_only,
    summarize_job,
    transition_item_status,
    transition_job_status,
)
from app.services.batch_pipeline import process_policy_bundle
from app.services.records import ApiError
from app.services.s3_client import (
    S3Storage,
    collect_day_artifacts,
    collect_day_old_artifacts,
)
from app.services.s3_layout import (
    ContractIntake,
    HourlyArtifact,
    LocalOldPdf,
    PolicyBundle,
    intake_contracts,
    scan_local_old_pdfs,
)
from app.services.workbench_settings import ensure_settings

logger = logging.getLogger(__name__)
_S3_URI_DATE_RE = re.compile(r"^inbound://(?P<yyyy>\d{4})/(?P<mm>\d{2})/(?P<dd>\d{2})/")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _new_id(prefix: str) -> str:
    return f"{prefix}-{secrets.token_hex(4)}"


def _resolve_scan_date_prefix(prefix_hint: str | None) -> str | None:
    """Accept ppf/new/2026/11/18[/09]/ or bare 2026/11/18."""
    if not prefix_hint:
        return None
    raw = prefix_hint.strip().strip("/")
    parts = raw.split("/")
    for i in range(len(parts) - 2):
        if (
            len(parts[i]) == 4
            and parts[i].isdigit()
            and len(parts[i + 1]) == 2
            and parts[i + 1].isdigit()
            and len(parts[i + 2]) == 2
            and parts[i + 2].isdigit()
        ):
            return "/".join(parts[i : i + 3])
    return None


def _sha256_file(path: Path) -> str:
    if not path.is_file():
        return ""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _find_by_idempotency(session: Session, key: str | None) -> BatchJobRow | None:
    if not key:
        return None
    return session.scalar(select(BatchJobRow).where(BatchJobRow.idempotency_key == key))


def _resolve_old_source_config(
    session: Session,
    settings: Settings,
) -> tuple[str, str]:
    stored = ensure_settings(session, settings)
    mode = str(getattr(stored, "old_source_mode", "LOCAL_DIR") or "LOCAL_DIR").strip().upper()
    if mode not in {"LOCAL_DIR", "S3_PREFIX"}:
        mode = "LOCAL_DIR"
    s3_root = (
        (getattr(stored, "old_scan_prefix", None) or "").strip()
        or settings.resolved_old_s3_root
    )
    return ("S3" if mode == "S3_PREFIX" else "LOCAL", s3_root)


def _old_source_from_job(
    job: BatchJobRow,
    session: Session,
    settings: Settings,
) -> tuple[str, str]:
    """Prefer the job snapshot so resume keeps the original old-PDF source mode."""
    cfg = job.config_json if isinstance(job.config_json, dict) else {}
    kind = str(cfg.get("oldSourceKind") or "").strip().upper()
    if kind in {"LOCAL", "S3"}:
        root = str(cfg.get("oldS3Root") or "").strip() or settings.resolved_old_s3_root
        return kind, root
    return _resolve_old_source_config(session, settings)


def _old_exists(storage: S3Storage, key: str, source_kind: str) -> bool:
    if not key:
        return False
    if source_kind == "S3":
        return storage.exists(key)
    return Path(key).is_file()


def _merge_waiting_pairs(
    session: Session,
    storage: S3Storage,
    settings: Settings,
    *,
    job_id: str,
    new_artifacts: list[HourlyArtifact],
    local_olds: list[LocalOldPdf],
    s3_olds: list[HourlyArtifact],
    old_source_kind: str,
    old_s3_root: str,
) -> tuple[list[ContractIntake], dict[str, list[BatchJobItemRow]]]:
    """Scan current batch inputs and cross-pair historical SKIPPED(WAITING_PAIR) items."""
    intakes = intake_contracts(
        new_artifacts,
        local_olds,
        s3_olds=s3_olds,
        old_source_kind=old_source_kind,
    )
    by_policy: dict[str, ContractIntake] = {row.policy_no: row for row in intakes}

    waiting_rows = list(
        session.scalars(
            select(BatchJobItemRow)
            .where(BatchJobItemRow.pairing_state == "WAITING_PAIR")
            .order_by(BatchJobItemRow.created_at.desc())
        ).all()
    )
    waiting_by_policy: dict[str, list[BatchJobItemRow]] = {}
    for w in waiting_rows:
        waiting_by_policy.setdefault(w.policy_no, []).append(w)

    # Also inspect any S3 new/old keys directly if date differs for waiting items.
    extra_local_olds: dict[str, LocalOldPdf] = {item.policy_no: item for item in local_olds}
    extra_s3_olds: dict[str, HourlyArtifact] = {item.policy_no: item for item in s3_olds}
    extra_s3_news: dict[str, HourlyArtifact] = {item.policy_no: item for item in new_artifacts}

    repaired_targets: dict[str, list[BatchJobItemRow]] = {}

    for policy_no, hist_items in waiting_by_policy.items():
        cur = by_policy.get(policy_no)
        # If current day scan already paired both sides cleanly, mark older waiting items REPAIRED.
        if cur is not None and not cur.skip_reason:
            repaired_targets[policy_no] = hist_items
            continue

        resolved_new_key = cur.new_pdf_key if (cur and cur.new_pdf_key) else ""
        resolved_new_name = cur.new_name if (cur and cur.new_name) else ""
        resolved_old_key = cur.old_pdf_key if (cur and cur.old_pdf_key) else ""
        resolved_old_name = cur.old_name if (cur and cur.old_name) else ""
        resolved_old_kind = cur.old_source_kind if cur else old_source_kind
        yyyy = cur.yyyy if cur else datetime.now().strftime("%Y")
        mm = cur.mm if cur else datetime.now().strftime("%m")
        dd = cur.dd if cur else datetime.now().strftime("%d")
        hour = cur.hour if cur else "00"

        for hist in hist_items:
            if not resolved_new_key and hist.new_pdf_key and storage.exists(hist.new_pdf_key):
                resolved_new_key = hist.new_pdf_key
                resolved_new_name = hist.new_pdf_name or Path(hist.new_pdf_key).name
                m = _S3_URI_DATE_RE.match(hist.s3_uri or "")
                if m:
                    yyyy, mm, dd = m.group("yyyy"), m.group("mm"), m.group("dd")
            hist_old_kind = getattr(hist, "old_source_kind", None) or "LOCAL"
            if not resolved_old_key and hist.old_pdf_key and _old_exists(storage, hist.old_pdf_key, hist_old_kind):
                resolved_old_key = hist.old_pdf_key
                resolved_old_name = hist.old_pdf_name or Path(hist.old_pdf_key).name
                resolved_old_kind = hist_old_kind

        # Last-chance lookup in current S3 roots without date restriction when one side waited earlier
        if not resolved_new_key and policy_no in extra_s3_news:
            art = extra_s3_news[policy_no]
            resolved_new_key = art.key
            resolved_new_name = art.filename
            yyyy, mm, dd, hour = art.yyyy, art.mm, art.dd, art.hh
        if not resolved_old_key:
            if old_source_kind == "S3":
                if policy_no in extra_s3_olds:
                    art = extra_s3_olds[policy_no]
                    resolved_old_key = art.key
                    resolved_old_name = art.filename
                    resolved_old_kind = "S3"
            elif policy_no in extra_local_olds:
                lold = extra_local_olds[policy_no]
                resolved_old_key = lold.path
                resolved_old_name = lold.filename
                resolved_old_kind = "LOCAL"
        if not resolved_old_key and old_source_kind == "S3":
            all_olds = collect_day_old_artifacts(storage, old_s3_root, date_prefix=None)
            match_old = next((a for a in all_olds if a.policy_no == policy_no), None)
            if match_old is not None:
                resolved_old_key = match_old.key
                resolved_old_name = match_old.filename
                resolved_old_kind = "S3"

        if resolved_new_key and resolved_old_key:
            by_policy[policy_no] = ContractIntake(
                policy_no=policy_no,
                yyyy=yyyy,
                mm=mm,
                dd=dd,
                old_pdf_key=resolved_old_key,
                new_pdf_key=resolved_new_key,
                old_name=resolved_old_name or f"{policy_no}.pdf",
                new_name=resolved_new_name or f"{policy_no}.pdf",
                skip_reason="",
                hour=hour,
                old_source_kind=resolved_old_kind,
            )
            repaired_targets[policy_no] = hist_items
            add_event(
                session,
                job_id,
                "scan",
                f"{policy_no} 跨批补齐配对成功，纳入本轮核对",
            )

    merged = [by_policy[k] for k in sorted(by_policy)]
    return merged, repaired_targets


def _execute_ready_bundles(
    session: Session,
    storage: S3Storage,
    settings: Settings,
    *,
    job_id: str,
    ready: list[tuple[str, PolicyBundle]],
    session_factory: sessionmaker | None,
) -> BatchJobRow:
    factory = session_factory

    def _job_is_cancelling() -> bool:
        if factory is not None:
            with factory() as probe:
                current = probe.get(BatchJobRow, job_id)
                return current is not None and current.status in {"CANCELLING", "CANCELLED"}
        session.expire_all()
        current = session.get(BatchJobRow, job_id)
        return current is not None and current.status in {"CANCELLING", "CANCELLED"}

    def _skip_cancelled(item_id: str) -> None:
        if factory is not None:
            with factory() as worker:
                row = worker.get(BatchJobItemRow, item_id)
                if row is not None and row.status == "PENDING":
                    transition_item_status(row, "SKIPPED")
                    row.skip_reason = "CANCELLED"
                    row.pairing_state = "PAIRED"
                    row.error_message = "任务已取消，该合同未开始"
                    row.finished_at = _now()
                    row.updated_at = row.finished_at
                    add_event(
                        worker,
                        job_id,
                        "item",
                        f"{row.policy_no} 因取消未执行",
                        item_id=item_id,
                        level="warning",
                    )
                    refresh_job_counts(worker, job_id)
                    worker.commit()
            return
        row = session.get(BatchJobItemRow, item_id)
        if row is not None and row.status == "PENDING":
            transition_item_status(row, "SKIPPED")
            row.skip_reason = "CANCELLED"
            row.pairing_state = "PAIRED"
            row.error_message = "任务已取消，该合同未开始"
            row.finished_at = _now()
            row.updated_at = row.finished_at
            add_event(
                session,
                job_id,
                "item",
                f"{row.policy_no} 因取消未执行",
                item_id=item_id,
                level="warning",
            )
            refresh_job_counts(session, job_id)
            session.commit()

    def _run_one(item_id: str, bundle: PolicyBundle) -> str:
        if _job_is_cancelling():
            _skip_cancelled(item_id)
            return "SKIPPED"
        if factory is None:
            return process_policy_bundle(
                storage=storage,
                settings=settings,
                session=session,
                job_id=job_id,
                item_id=item_id,
                bundle=bundle,
            )
        with factory() as worker_session:
            status = process_policy_bundle(
                storage=storage,
                settings=settings,
                session=worker_session,
                job_id=job_id,
                item_id=item_id,
                bundle=bundle,
            )
            worker_session.commit()
            return status

    def _mark_unhandled_failure(
        target_session: Session,
        item_id: str,
        bundle: PolicyBundle,
        exc: Exception,
        tb: str,
    ) -> None:
        row = target_session.get(BatchJobItemRow, item_id)
        if row is not None and row.status in {"PENDING", "RUNNING"}:
            transition_item_status(row, "FAILED")
            row.error_message = str(exc)[:2000]
            row.finished_at = _now()
            row.updated_at = row.finished_at
            if row.started_at is not None:
                row.duration_ms = max(
                    0, int((row.finished_at - _as_utc(row.started_at)).total_seconds() * 1000)
                )
            add_event(
                target_session,
                job_id,
                "item",
                f"{bundle.policy_no} 执行异常：{str(exc)[:180]}",
                item_id=item_id,
                level="error",
                detail=tb,
            )
            refresh_job_counts(target_session, job_id)
            target_session.commit()

    if factory is None or settings.batch_concurrency <= 1 or len(ready) <= 1:
        for item_id, bundle in ready:
            try:
                _run_one(item_id, bundle)
            except Exception as exc:  # noqa: BLE001
                _mark_unhandled_failure(session, item_id, bundle, exc, traceback.format_exc())
    else:
        with ThreadPoolExecutor(max_workers=settings.batch_concurrency) as pool:
            future_map = {
                pool.submit(_run_one, item_id, bundle): (item_id, bundle)
                for item_id, bundle in ready
            }
            for future in as_completed(future_map):
                item_id, bundle = future_map[future]
                try:
                    future.result()
                except Exception as exc:  # noqa: BLE001
                    with factory() as err_session:
                        _mark_unhandled_failure(
                            err_session, item_id, bundle, exc, traceback.format_exc()
                        )

    session.expire_all()
    job = session.get(BatchJobRow, job_id)
    assert job is not None
    refreshed = list(
        session.scalars(select(BatchJobItemRow).where(BatchJobItemRow.job_id == job.id)).all()
    )
    summarize_job(job, refreshed)
    add_event(
        session,
        job.id,
        "finish",
        f"任务结束：{job.status}，成功 {job.success_items}，失败 {job.failed_items}，跳过 {job.skipped_items}",
    )
    try:
        from app.services.alert_notify import notify_batch_job_finished

        notify_batch_job_finished(session, settings, job, refreshed)
    except Exception:  # noqa: BLE001
        logger.warning("batch alert notify skipped", exc_info=True)
    session.commit()
    return job


def run_batch(
    session: Session,
    storage: S3Storage,
    settings: Settings,
    *,
    trigger: str,
    prefix: str | None = None,
    session_factory: sessionmaker | None = None,
    actor: str | None = None,
    idempotency_key: str | None = None,
    wait_for_completion: bool = True,
) -> BatchJobRow:
    if not storage.configured():
        raise RuntimeError("对象存储未配置")

    clean_idem = (idempotency_key or "").strip() or None
    existing = _find_by_idempotency(session, clean_idem)
    if existing is not None:
        return existing

    now = _now()
    source = "QINGCLOUD"
    who = actor or ("scheduler" if trigger == "SCHEDULE" else "manual")
    date_prefix = _resolve_scan_date_prefix(prefix)
    if date_prefix is None:
        date_prefix = now.astimezone().strftime("%Y/%m/%d")
    old_source_kind, old_s3_root = _resolve_old_source_config(session, settings)
    job = BatchJobRow(
        id=_new_id("BJ"),
        created_at=now,
        updated_at=now,
        started_at=None,
        trigger=trigger,
        status="PENDING",
        s3_prefix=prefix or settings.s3_new_pdf_root,
        total_items=0,
        success_items=0,
        failed_items=0,
        error_summary="",
        name=f"合同比对 {source} {now.astimezone().strftime('%m-%d %H:%M')}",
        job_type="CONTRACT_COMPARE",
        actor=who,
        source=source,
        rules_version=RULES_VERSION,
        exec_version=EXEC_VERSION,
        config_json={
            "datePrefix": date_prefix,
            "oldContractDir": settings.old_contract_dir,
            "oldSourceKind": old_source_kind,
            "oldS3Root": old_s3_root if old_source_kind == "S3" else "",
            "newRoot": settings.s3_new_pdf_root,
        },
        idempotency_key=clean_idem,
    )
    try:
        session.add(job)
        session.flush()
        add_event(session, job.id, "create", "任务已创建，尚未扫描合同")
        session.commit()
    except IntegrityError:
        session.rollback()
        if clean_idem:
            winner = _find_by_idempotency(session, clean_idem)
            if winner is not None:
                return winner
        raise

    transition_job_status(job, "RUNNING")
    job.started_at = _now()
    job.updated_at = job.started_at
    session.commit()

    job_id = job.id
    try:
        new_artifacts = collect_day_artifacts(storage, settings, date_prefix)
        if old_source_kind == "S3":
            s3_olds = collect_day_old_artifacts(storage, old_s3_root, date_prefix)
            local_olds: list[LocalOldPdf] = []
        else:
            local_olds = scan_local_old_pdfs(Path(settings.old_contract_dir))
            s3_olds = []
        intakes, repaired_targets = _merge_waiting_pairs(
            session,
            storage,
            settings,
            job_id=job_id,
            new_artifacts=new_artifacts,
            local_olds=local_olds,
            s3_olds=s3_olds,
            old_source_kind=old_source_kind,
            old_s3_root=old_s3_root,
        )
    except Exception as exc:
        transition_job_status(job, "FAILED")
        job.error_summary = str(exc)[:2000]
        finished = _now()
        job.finished_at = finished
        job.updated_at = finished
        job.progress = 0
        if job.started_at is not None:
            job.duration_ms = max(
                0, int((finished - _as_utc(job.started_at)).total_seconds() * 1000)
            )
        add_event(
            session,
            job_id,
            "scan",
            "扫描合同失败",
            level="error",
            detail=traceback.format_exc(),
        )
        try:
            from app.services.alert_notify import notify_batch_scan_failed

            notify_batch_scan_failed(session, settings, job)
        except Exception:  # noqa: BLE001
            logger.warning("batch scan alert notify skipped", exc_info=True)
        session.commit()
        return job

    ready: list[tuple[str, PolicyBundle]] = []
    created_items: list[BatchJobItemRow] = []
    created = _now()
    for intake in intakes:
        skipped = bool(intake.skip_reason)
        is_waiting = intake.skip_reason in {"MISSING_NEW", "MISSING_OLD"}
        item = BatchJobItemRow(
            id=_new_id("BI"),
            job_id=job_id,
            policy_no=intake.policy_no,
            status="SKIPPED" if skipped else "PENDING",
            s3_uri=f"inbound://{intake.yyyy}/{intake.mm}/{intake.dd}/{intake.policy_no}",
            xml_key="",
            old_pdf_key=intake.old_pdf_key,
            new_pdf_key=intake.new_pdf_key,
            contract_name=intake.old_name or intake.new_name or intake.policy_no,
            old_pdf_name=intake.old_name,
            new_pdf_name=intake.new_name,
            old_sha256=(
                _sha256_file(Path(intake.old_pdf_key))
                if intake.old_pdf_key and intake.old_source_kind != "S3"
                else ""
            ),
            new_sha256="",
            skip_reason=intake.skip_reason,
            pairing_state="WAITING_PAIR" if is_waiting else "PAIRED",
            old_source_kind=intake.old_source_kind,
            error_message=(
                "缺少新合同，保留待配对"
                if intake.skip_reason == "MISSING_NEW"
                else "缺少旧合同，保留待配对"
                if intake.skip_reason == "MISSING_OLD"
                else ""
            ),
            created_at=created,
            updated_at=created,
            finished_at=created if skipped else None,
        )
        session.add(item)
        created_items.append(item)
        if skipped:
            add_event(
                session,
                job_id,
                "item",
                f"{intake.policy_no} 跳过：{item.error_message}",
                item_id=item.id,
                level="warning",
            )
        else:
            ready.append(
                (
                    item.id,
                    PolicyBundle(
                        yyyy=intake.yyyy,
                        mm=intake.mm,
                        dd=intake.dd,
                        policy_no=intake.policy_no,
                        old_pdf_key=intake.old_pdf_key,
                        new_pdf_key=intake.new_pdf_key,
                        xml_key=None,
                        hour=intake.hour,
                        old_source_kind=intake.old_source_kind,
                    ),
                )
            )

    for _pol, old_items in repaired_targets.items():
        for hist in old_items:
            hist.pairing_state = "REPAIRED"
            hist.repaired_by_job_id = job_id
            hist.updated_at = created

    summarize_counts_only(job, created_items)
    job.updated_at = _now()
    scan_message = (
        "本次扫描没有合同"
        if not intakes
        else f"扫描完成（旧件来源：{'青云对象存储' if old_source_kind == 'S3' else '本地目录'}），共 {len(intakes)} 份，其中 {len(ready)} 份进入比对"
    )
    add_event(session, job_id, "scan", scan_message)
    session.commit()

    if (
        not wait_for_completion
        and session_factory is not None
        and ready
    ):
        ready_snapshot = list(ready)

        def _bg_execute() -> None:
            try:
                with session_factory() as bg_session:
                    _execute_ready_bundles(
                        bg_session,
                        storage,
                        settings,
                        job_id=job_id,
                        ready=ready_snapshot,
                        session_factory=session_factory,
                    )
            except Exception:  # noqa: BLE001
                logger.exception("background batch execute failed job=%s", job_id)

        threading.Thread(
            target=_bg_execute,
            name=f"batch-exec-{job_id}",
            daemon=True,
        ).start()
        session.expire_all()
        return session.get(BatchJobRow, job_id) or job

    return _execute_ready_bundles(
        session,
        storage,
        settings,
        job_id=job_id,
        ready=ready,
        session_factory=session_factory,
    )


def _date_parts_for_item(item: BatchJobItemRow, job: BatchJobRow) -> tuple[str, str, str]:
    m = _S3_URI_DATE_RE.match(item.s3_uri or "")
    if m:
        return (m.group("yyyy"), m.group("mm"), m.group("dd"))
    cfg = job.config_json if isinstance(job.config_json, dict) else {}
    dp = str(cfg.get("datePrefix") or "").strip("/")
    parts = dp.split("/")
    if len(parts) == 3 and all(p.isdigit() for p in parts):
        return (parts[0], parts[1], parts[2])
    now = datetime.now()
    return (f"{now.year:04d}", f"{now.month:02d}", f"{now.day:02d}")


def _resolve_resume_paths(
    storage: S3Storage,
    settings: Settings,
    job: BatchJobRow,
    item: BatchJobItemRow,
    local_olds_by_policy: dict[str, LocalOldPdf],
    s3_olds_by_policy: dict[str, HourlyArtifact],
    s3_news_by_policy: dict[str, HourlyArtifact],
) -> tuple[str, str, str]:
    """Locate surviving old/new PDFs across original, work/, failed/, or drop dirs."""
    yyyy, mm, dd = _date_parts_for_item(item, job)
    work_key = f"{settings.s3_prefix if settings.s3_prefix.endswith('/') else settings.s3_prefix + '/'}work/{job.id}/{item.policy_no}/"
    failed_key = f"{settings.s3_prefix if settings.s3_prefix.endswith('/') else settings.s3_prefix + '/'}failed/{yyyy}/{mm}/{dd}/{item.policy_no}/"
    old_kind = (getattr(item, "old_source_kind", None) or "LOCAL").upper()

    old_key = ""
    if old_kind == "S3":
        for cand in (
            item.old_pdf_key,
            f"{work_key}old-platform.pdf",
            f"{failed_key}old-platform.pdf",
        ):
            if cand and storage.exists(cand):
                old_key = cand
                break
        if not old_key and item.policy_no in s3_olds_by_policy:
            old_key = s3_olds_by_policy[item.policy_no].key
    else:
        for cand_str in (
            item.old_pdf_key,
            str(Path(settings.old_contract_dir) / "failed" / yyyy / mm / dd / item.policy_no / "old-platform.pdf"),
        ):
            if cand_str and Path(cand_str).is_file():
                old_key = str(Path(cand_str).resolve())
                break
        if not old_key and item.policy_no in local_olds_by_policy:
            old_key = local_olds_by_policy[item.policy_no].path

    new_key = ""
    for cand in (
        item.new_pdf_key,
        f"{work_key}new-platform.pdf",
        f"{failed_key}new-platform.pdf",
    ):
        if cand and storage.exists(cand):
            new_key = cand
            break
    if not new_key and item.policy_no in s3_news_by_policy:
        new_key = s3_news_by_policy[item.policy_no].key

    return old_key, new_key, old_kind


def resume_batch_job(
    session: Session,
    storage: S3Storage,
    settings: Settings,
    *,
    job_id: str,
    session_factory: sessionmaker | None = None,
    actor: str = "manual",
    include_skipped: bool = False,
    wait_for_completion: bool = True,
) -> BatchJobRow:
    if not storage.configured():
        raise ApiError(503, "s3_not_configured", "青云对象存储未配置，无法执行续跑")
    job = session.get(BatchJobRow, job_id)
    if job is None:
        raise ApiError(404, "not_found", "未找到批量任务")
    cur_status = public_status(job.status)
    if cur_status not in {"INTERRUPTED", "FAILED", "COMPLETED_WITH_ERRORS"}:
        raise ApiError(
            409,
            "invalid_state",
            f"当前任务状态为 {cur_status}，仅已中断、失败或包含异常的批次可断点续跑",
        )

    items = list(
        session.scalars(
            select(BatchJobItemRow)
            .where(BatchJobItemRow.job_id == job_id)
            .order_by(BatchJobItemRow.policy_no)
        ).all()
    )
    if not items:
        raise ApiError(409, "invalid_state", "该批次无合同明细，请直接触发一次新的手动跑批")

    retry_statuses = {"FAILED", "INTERRUPTED", "PENDING"}
    if include_skipped:
        retry_statuses.add("SKIPPED")
    targets = [item for item in items if item.status in retry_statuses]
    if not targets:
        raise ApiError(409, "invalid_state", "该批次没有需要重试的失败或中断合同")

    cfg: dict[str, Any] = job.config_json if isinstance(job.config_json, dict) else {}
    date_prefix = str(cfg.get("datePrefix") or _now().astimezone().strftime("%Y/%m/%d"))
    old_kind_cfg, old_s3_root = _old_source_from_job(job, session, settings)
    local_olds = (
        {x.policy_no: x for x in scan_local_old_pdfs(Path(settings.old_contract_dir))}
        if old_kind_cfg != "S3"
        else {}
    )
    s3_olds = (
        {x.policy_no: x for x in collect_day_old_artifacts(storage, old_s3_root, date_prefix)}
        if old_kind_cfg == "S3"
        else {}
    )
    s3_news = {x.policy_no: x for x in collect_day_artifacts(storage, settings, date_prefix)}

    ready: list[tuple[str, PolicyBundle]] = []
    now = _now()
    for item in targets:
        old_key, new_key, resolved_kind = _resolve_resume_paths(
            storage,
            settings,
            job,
            item,
            local_olds,
            s3_olds,
            s3_news,
        )
        if not old_key or not new_key:
            transition_item_status(item, "FAILED")
            item.error_message = "续跑定位失败：缺少旧版或新版 PDF 文件"
            item.finished_at = now
            item.updated_at = now
            continue
        yyyy, mm, dd = _date_parts_for_item(item, job)
        transition_item_status(item, "PENDING")
        item.old_pdf_key = old_key
        item.new_pdf_key = new_key
        item.old_source_kind = resolved_kind
        item.skip_reason = ""
        item.pairing_state = "PAIRED"
        item.error_message = ""
        item.started_at = None
        item.finished_at = None
        item.updated_at = now
        ready.append(
            (
                item.id,
                PolicyBundle(
                    yyyy=yyyy,
                    mm=mm,
                    dd=dd,
                    policy_no=item.policy_no,
                    old_pdf_key=old_key,
                    new_pdf_key=new_key,
                    xml_key=None,
                    hour="00",
                    old_source_kind=resolved_kind,
                ),
            )
        )

    skipped_ok = sum(1 for item in items if item.status == "SUCCESS")
    transition_job_status(job, "RUNNING")
    job.error_summary = ""
    job.finished_at = None
    job.updated_at = now
    summarize_counts_only(job, items)
    add_event(
        session,
        job.id,
        "recover",
        f"操作人 {actor} 发起断点续跑：跳过 {skipped_ok} 份已成功合同，重新执行 {len(ready)} 份待恢复合同"
        + ("（含跳过项）" if include_skipped else ""),
    )
    session.commit()

    if (
        not wait_for_completion
        and session_factory is not None
        and ready
    ):
        ready_snapshot = list(ready)
        resume_job_id = job.id

        def _bg_resume() -> None:
            try:
                with session_factory() as bg_session:
                    _execute_ready_bundles(
                        bg_session,
                        storage,
                        settings,
                        job_id=resume_job_id,
                        ready=ready_snapshot,
                        session_factory=session_factory,
                    )
            except Exception:  # noqa: BLE001
                logger.exception("background batch resume failed job=%s", resume_job_id)

        threading.Thread(
            target=_bg_resume,
            name=f"batch-resume-{resume_job_id}",
            daemon=True,
        ).start()
        session.expire_all()
        return session.get(BatchJobRow, resume_job_id) or job

    return _execute_ready_bundles(
        session,
        storage,
        settings,
        job_id=job.id,
        ready=ready,
        session_factory=session_factory,
    )


def ensure_tmp_dir(settings: Settings) -> Path:
    root = Path(settings.batch_tmp_dir) if settings.batch_tmp_dir else Path(".data") / "batch-tmp"
    root.mkdir(parents=True, exist_ok=True)
    return root
