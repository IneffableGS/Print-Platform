from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
import multiprocessing
import re
import secrets
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pymupdf
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models.pdf_compare import PdfCompareTaskRow
from app.services.pdf_compare.engine import compare_pdf_bytes
from app.services.records import ApiError

MAX_BYTES = 40 * 1024 * 1024
TASK_ID = re.compile(r"^PC-[0-9A-F]{8}$")
REVIEW_STATUSES = {"unreviewed", "confirmed", "rejected"}
_EXECUTOR = ThreadPoolExecutor(max_workers=2, thread_name_prefix="pdf-compare")
_CANCEL_LOCK = threading.Lock()
_CANCELLED: set[str] = set()
_ACTIVE_PROCS: dict[str, Any] = {}


def _check_pdf_page_limit(old_bytes: bytes, new_bytes: bytes, settings: Settings) -> None:
    max_pages = int(getattr(settings, "compare_max_pages", 300) or 0)
    if max_pages <= 0:
        return
    for raw in (old_bytes, new_bytes):
        if not raw or b"%PDF" not in raw[:1024]:
            continue
        try:
            doc = pymupdf.open(stream=raw, filetype="pdf")
            try:
                if doc.page_count > max_pages:
                    raise ApiError(
                        413,
                        "too_many_pages",
                        f"单个 PDF 页数超过上限（{doc.page_count} > {max_pages} 页）",
                    )
            finally:
                doc.close()
        except ApiError:
            raise
        except Exception:
            # Corrupt or encrypted PDFs proceed to fail-closed INCOMPLETE verdict in engine.
            continue


def _compare_pdf_subprocess_entry(
    old_path_str: str,
    new_path_str: str,
    task_id: str,
    old_name: str,
    new_name: str,
    heatmap_dir_str: str,
    document_type: str | None,
    llm_cfg: dict[str, Any] | None,
    llm_enabled: bool | None,
    out_json_path_str: str,
    err_txt_path_str: str,
    progress_json_path_str: str,
) -> None:
    """Isolated OS child process for interactive single-document PDF comparison."""
    progress_path = Path(progress_json_path_str)

    def _write_progress(stage: str, message: str, percent: int) -> None:
        try:
            payload = json.dumps(
                {"stage": stage, "message": message, "percent": int(percent)},
                ensure_ascii=False,
            )
            progress_path.write_text(payload, encoding="utf-8")
        except Exception:
            pass

    try:
        old_bytes = Path(old_path_str).read_bytes()
        new_bytes = Path(new_path_str).read_bytes()
        result = compare_pdf_bytes(
            old_bytes,
            new_bytes,
            task_id=task_id,
            old_name=old_name,
            new_name=new_name,
            heatmap_dir=Path(heatmap_dir_str),
            document_type=document_type,
            include_core_checks=True,
            llm_assist_config=llm_cfg,
            llm_enabled=llm_enabled,
            progress_callback=_write_progress,
        )
        Path(out_json_path_str).write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    except BaseException as exc:  # noqa: BLE001
        try:
            Path(err_txt_path_str).write_text(
                f"{type(exc).__name__}: {str(exc)[:400]}",
                encoding="utf-8",
            )
        except Exception:
            pass
        raise


def _can_use_compare_subprocess(settings: Settings) -> bool:
    if not bool(getattr(settings, "compare_use_subprocess", True)):
        return False
    if getattr(compare_pdf_bytes, "__module__", "") != "app.services.pdf_compare.engine":
        return False
    if "pytest" in sys.modules and not bool(getattr(settings, "_force_subprocess_in_test", False)):
        return False
    return True


def _run_compare_isolated(
    *,
    settings: Settings,
    task_id: str,
    old_path: Path,
    new_path: Path,
    old_bytes: bytes,
    new_bytes: bytes,
    old_name: str,
    new_name: str,
    heatmap_dir: Path,
    document_type: str | None,
    llm_cfg: dict[str, Any] | None,
    llm_enabled: bool | None,
) -> dict[str, Any]:
    if not _can_use_compare_subprocess(settings):
        return compare_pdf_bytes(
            old_bytes,
            new_bytes,
            task_id=task_id,
            old_name=old_name,
            new_name=new_name,
            heatmap_dir=heatmap_dir,
            document_type=document_type,
            include_core_checks=True,
            llm_assist_config=llm_cfg,
            llm_enabled=llm_enabled,
        )

    timeout_sec = max(1, int(getattr(settings, "compare_task_timeout_seconds", 480) or 480))
    out_json_path = old_path.parent / "_compare_result.tmp.json"
    err_txt_path = old_path.parent / "_compare_error.tmp.txt"
    progress_json_path = old_path.parent / "_compare_progress.tmp.json"
    mp_ctx = multiprocessing.get_context("spawn")
    proc = mp_ctx.Process(
        target=_compare_pdf_subprocess_entry,
        args=(
            str(old_path),
            str(new_path),
            task_id,
            old_name,
            new_name,
            str(heatmap_dir),
            document_type,
            llm_cfg,
            llm_enabled,
            str(out_json_path),
            str(err_txt_path),
            str(progress_json_path),
        ),
        daemon=True,
    )
    with _CANCEL_LOCK:
        if task_id in _CANCELLED:
            raise InterruptedError("任务已取消")
        _ACTIVE_PROCS[task_id] = proc
    started = time.monotonic()
    try:
        proc.start()
        while proc.is_alive():
            proc.join(timeout=0.25)
            if _is_cancelled(task_id):
                try:
                    proc.kill()
                except Exception:
                    pass
                proc.join(timeout=2.0)
                raise InterruptedError("任务已取消")
            if (time.monotonic() - started) > timeout_sec:
                try:
                    proc.kill()
                except Exception:
                    pass
                proc.join(timeout=2.0)
                raise TimeoutError(f"单文档比对子进程超时（超过 {timeout_sec} 秒），已强制终止")
        if proc.exitcode != 0 or not out_json_path.is_file():
            child_err = ""
            if err_txt_path.is_file():
                try:
                    child_err = err_txt_path.read_text(encoding="utf-8").strip()
                except Exception:
                    child_err = ""
            detail = f"：{child_err}" if child_err else ""
            raise RuntimeError(f"比对隔离子进程异常退出（exitcode={proc.exitcode}）{detail}")
        return json.loads(out_json_path.read_text(encoding="utf-8"))
    finally:
        with _CANCEL_LOCK:
            _ACTIVE_PROCS.pop(task_id, None)
        for tmp_file in (out_json_path, err_txt_path, progress_json_path):
            try:
                tmp_file.unlink(missing_ok=True)
            except Exception:
                pass


def _build_failed_task_result(
    *,
    task_id: str,
    old_name: str,
    new_name: str,
    old_size: int,
    new_size: int,
    exc: Exception,
) -> tuple[dict[str, Any], str]:
    exc_name = type(exc).__name__
    exc_detail = str(exc).strip()
    err_summary = f"{exc_name}: {exc_detail}" if exc_detail else exc_name
    err_summary = err_summary[:500]
    if isinstance(exc, TimeoutError):
        statement = f"比对过程失败（{exc_detail or '任务执行超时'}）。不能把失败当成两份 PDF 一致。"
    elif exc_detail:
        statement = f"比对过程失败（{exc_detail[:180]}）。不能把失败当成两份 PDF 一致。"
    else:
        statement = "比对过程失败。不能把失败当成两份 PDF 一致。"
    result = {
        "id": task_id,
        "status": "failed",
        "verdict": "无法判定",
        "statement": statement,
        "oldFile": {"name": old_name, "size": old_size, "sha256": "", "pageCount": 0, "pdfVersion": ""},
        "newFile": {"name": new_name, "size": new_size, "sha256": "", "pageCount": 0, "pdfVersion": ""},
        "summary": {
            "oldPageCount": 0,
            "newPageCount": 0,
            "matchedPages": 0,
            "addedPages": 0,
            "missingPages": 0,
            "splitMergeCandidates": 0,
            "diffCount": 0,
            "highRiskCount": 0,
            "reviewCount": 0,
            "coverage": {
                "text": "failed",
                "tables": "failed",
                "vectors": "failed",
                "images": "failed",
                "visual": "failed",
                "ocr": "failed",
                "qr": "failed",
                "notes": [f"引擎异常：{err_summary[:260]}"],
            },
        },
        "pageMatches": [],
        "diffs": [],
        "preflight": {
            "old": {"ok": False, "error": "比对未完成"},
            "new": {"ok": False, "error": "比对未完成"},
        },
        "limitations": [],
        "error": err_summary,
    }
    return result, err_summary


def new_task_id() -> str:
    return f"PC-{secrets.token_hex(4).upper()}"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _name(raw: str) -> str:
    name = Path(raw or "").name.strip() or "document.pdf"
    return name[:300]


def run_task(
    session: Session,
    settings: Settings,
    *,
    old_name: str,
    new_name: str,
    old_bytes: bytes,
    new_bytes: bytes,
    document_type: str | None = None,
    llm_enabled: bool | None = None,
) -> dict:
    if len(old_bytes) > MAX_BYTES or len(new_bytes) > MAX_BYTES:
        raise ApiError(413, "payload_too_large", "单个 PDF 不能超过 40MB")
    if not old_bytes or not new_bytes:
        raise ApiError(400, "validation_error", "打印服务商 PDF 和打印平台 PDF 都不能为空")
    _check_pdf_page_limit(old_bytes, new_bytes, settings)

    task_id = new_task_id()
    root = Path(settings.pdf_compare_dir)
    folder = root / task_id
    folder.mkdir(parents=True, exist_ok=True)
    old_path = folder / "old.pdf"
    new_path = folder / "new.pdf"
    old_path.write_bytes(old_bytes)
    new_path.write_bytes(new_bytes)

    now = _now()
    row = PdfCompareTaskRow(
        id=task_id,
        created_at=now,
        updated_at=now,
        finished_at=None,
        status="running",
        verdict="无法判定",
        old_file_name=_name(old_name),
        new_file_name=_name(new_name),
        old_size=len(old_bytes),
        new_size=len(new_bytes),
        old_sha256="",
        new_sha256="",
        old_path=str(old_path),
        new_path=str(new_path),
        error_message="",
        result_json=None,
        reviews_json={},
    )
    session.add(row)
    # Commit before the long compare so SQLite does not hold a write lock
    # for the whole OCR/diff run (that blocks login and other writes).
    from app.services.workbench_settings import get_llm_assist_config

    llm_cfg = get_llm_assist_config(session, settings)
    session.commit()
    old_file_name = row.old_file_name
    new_file_name = row.new_file_name

    try:
        result = _run_compare_isolated(
            settings=settings,
            task_id=task_id,
            old_path=old_path,
            new_path=new_path,
            old_bytes=old_bytes,
            new_bytes=new_bytes,
            old_name=old_file_name,
            new_name=new_file_name,
            heatmap_dir=folder / "heatmaps",
            document_type=document_type,
            llm_cfg=llm_cfg,
            llm_enabled=llm_enabled,
        )
        next_status = "succeeded"
        err_msg = ""
    except Exception as exc:
        result, err_msg = _build_failed_task_result(
            task_id=task_id,
            old_name=old_file_name,
            new_name=new_file_name,
            old_size=len(old_bytes),
            new_size=len(new_bytes),
            exc=exc,
        )
        next_status = "failed"

    finished = _now()
    row = session.get(PdfCompareTaskRow, task_id)
    if row is None:
        raise ApiError(500, "internal_error", "比对任务记录丢失")
    result["status"] = next_status
    result["createdAt"] = now.isoformat()
    result["finishedAt"] = finished.isoformat()
    result["reviews"] = row.reviews_json or {}
    row.status = next_status
    row.error_message = err_msg
    row.finished_at = finished
    row.updated_at = finished
    row.verdict = str(result.get("verdict") or "无法判定")
    row.old_sha256 = str((result.get("oldFile") or {}).get("sha256") or "")
    row.new_sha256 = str((result.get("newFile") or {}).get("sha256") or "")
    row.result_json = result
    session.flush()
    return _public(row)


def _public(row: PdfCompareTaskRow) -> dict:
    payload = dict(row.result_json or {})
    payload["id"] = row.id
    payload["status"] = row.status
    payload["verdict"] = row.verdict or payload.get("verdict") or "无法判定"
    payload["createdAt"] = row.created_at.isoformat()
    payload["finishedAt"] = row.finished_at.isoformat() if row.finished_at else None
    payload["reviews"] = row.reviews_json or {}
    if row.error_message and not payload.get("error"):
        payload["error"] = row.error_message
    if row.status in {"queued", "running"} and row.old_path:
        progress_file = Path(row.old_path).parent / "_compare_progress.tmp.json"
        if progress_file.is_file():
            try:
                prog = json.loads(progress_file.read_text(encoding="utf-8"))
                if isinstance(prog, dict) and prog.get("message"):
                    payload["progress"] = prog
                    payload["statement"] = str(prog["message"])
            except Exception:
                pass
    return payload


def _summary(row: PdfCompareTaskRow) -> dict:
    result = row.result_json or {}
    summary = result.get("summary") or {}
    return {
        "id": row.id,
        "status": row.status,
        "verdict": row.verdict,
        "createdAt": row.created_at.isoformat(),
        "finishedAt": row.finished_at.isoformat() if row.finished_at else None,
        "oldFileName": row.old_file_name,
        "newFileName": row.new_file_name,
        "diffCount": summary.get("diffCount") or 0,
        "highRiskCount": summary.get("highRiskCount") or 0,
        "reviewCount": summary.get("reviewCount") or 0,
    }


def get_task(session: Session, task_id: str) -> dict | None:
    if not TASK_ID.match(task_id):
        raise ApiError(400, "validation_error", "任务编号格式不正确")
    row = session.get(PdfCompareTaskRow, task_id)
    if row is None:
        return None
    return _public(row)


def get_heatmap_file(session: Session, settings: Settings, task_id: str, name: str) -> Path:
    if not TASK_ID.match(task_id):
        raise ApiError(400, "validation_error", "任务编号格式不正确")
    safe = Path(name).name
    if not safe.endswith(".png") or ".." in name:
        raise ApiError(400, "validation_error", "热力图文件名不正确")
    row = session.get(PdfCompareTaskRow, task_id)
    if row is None:
        raise ApiError(404, "not_found", "未找到比对任务")
    path = Path(settings.pdf_compare_dir) / task_id / "heatmaps" / safe
    if not path.is_file():
        raise ApiError(404, "not_found", "未找到热力图")
    return path


def list_tasks(session: Session, limit: int = 20) -> list[dict]:
    rows = session.scalars(
        select(PdfCompareTaskRow).order_by(PdfCompareTaskRow.created_at.desc()).limit(limit)
    ).all()
    return [_summary(row) for row in rows]


def set_review(session: Session, task_id: str, diff_id: str, status: str, note: str) -> dict:
    if not TASK_ID.match(task_id):
        raise ApiError(400, "validation_error", "任务编号格式不正确")
    if status not in REVIEW_STATUSES:
        raise ApiError(400, "validation_error", "复核状态只能是 unreviewed、confirmed 或 rejected")
    row = session.get(PdfCompareTaskRow, task_id)
    if row is None:
        raise ApiError(404, "not_found", "未找到比对任务")
    diffs = (row.result_json or {}).get("diffs") or []
    if not any(item.get("id") == diff_id for item in diffs):
        raise ApiError(404, "not_found", "未找到差异条目")
    reviews = dict(row.reviews_json or {})
    reviews[diff_id] = {
        "status": status,
        "note": (note or "")[:500],
        "updatedAt": _now().isoformat(),
    }
    row.reviews_json = reviews
    row.updated_at = _now()
    session.flush()
    return _public(row)


def _is_cancelled(task_id: str) -> bool:
    with _CANCEL_LOCK:
        return task_id in _CANCELLED


def _clear_cancelled(task_id: str) -> None:
    with _CANCEL_LOCK:
        _CANCELLED.discard(task_id)


def _execute_queued_task(engine: Any, settings: Settings, task_id: str) -> None:
    from sqlalchemy.orm import sessionmaker

    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    folder = Path(settings.pdf_compare_dir) / task_id
    with factory() as session:
        row = session.get(PdfCompareTaskRow, task_id)
        if row is None or row.status == "cancelled" or _is_cancelled(task_id):
            _clear_cancelled(task_id)
            return
        row.status = "running"
        row.updated_at = _now()
        session.commit()

        old_path = Path(row.old_path)
        new_path = Path(row.new_path)
        old_bytes = old_path.read_bytes()
        new_bytes = new_path.read_bytes()
        old_name = row.old_file_name
        new_name = row.new_file_name
        queued_doc_type = (row.result_json or {}).get("requestedDocumentType")
        queued_llm_enabled = (row.result_json or {}).get("requestedLlmEnabled")
        from app.services.workbench_settings import get_llm_assist_config

        llm_cfg = get_llm_assist_config(session, settings)

    if _is_cancelled(task_id):
        with factory() as session:
            row = session.get(PdfCompareTaskRow, task_id)
            if row is not None and row.status != "cancelled":
                row.status = "cancelled"
                row.verdict = "无法判定"
                row.finished_at = _now()
                row.updated_at = _now()
                session.commit()
        _clear_cancelled(task_id)
        return

    try:
        result = _run_compare_isolated(
            settings=settings,
            task_id=task_id,
            old_path=old_path,
            new_path=new_path,
            old_bytes=old_bytes,
            new_bytes=new_bytes,
            old_name=old_name,
            new_name=new_name,
            heatmap_dir=folder / "heatmaps",
            document_type=queued_doc_type,
            llm_cfg=llm_cfg,
            llm_enabled=queued_llm_enabled,
        )
        next_status = "succeeded"
        err_msg = ""
    except Exception as exc:
        result, err_msg = _build_failed_task_result(
            task_id=task_id,
            old_name=old_name,
            new_name=new_name,
            old_size=len(old_bytes),
            new_size=len(new_bytes),
            exc=exc,
        )
        next_status = "failed"

    finished = _now()
    with factory() as session:
        row = session.get(PdfCompareTaskRow, task_id)
        if row is None:
            _clear_cancelled(task_id)
            return
        if row.status == "cancelled" or _is_cancelled(task_id):
            row.status = "cancelled"
            row.verdict = "无法判定"
            row.finished_at = finished
            row.updated_at = finished
            payload = dict(row.result_json or {})
            payload["status"] = "cancelled"
            payload["verdict"] = "无法判定"
            payload["statement"] = "任务已取消，不能把未完成的比对当成一致。"
            row.result_json = payload
            session.commit()
            _clear_cancelled(task_id)
            return
        result["status"] = next_status
        result["createdAt"] = row.created_at.isoformat()
        result["finishedAt"] = finished.isoformat()
        result["reviews"] = row.reviews_json or {}
        row.status = next_status
        row.error_message = err_msg
        row.finished_at = finished
        row.updated_at = finished
        row.verdict = str(result.get("verdict") or "无法判定")
        row.old_sha256 = str((result.get("oldFile") or {}).get("sha256") or "")
        row.new_sha256 = str((result.get("newFile") or {}).get("sha256") or "")
        row.result_json = result
        session.commit()
    _clear_cancelled(task_id)


def enqueue_task(
    session: Session,
    engine: Any,
    settings: Settings,
    *,
    old_name: str,
    new_name: str,
    old_bytes: bytes,
    new_bytes: bytes,
    document_type: str | None = None,
    llm_enabled: bool | None = None,
) -> dict:
    if len(old_bytes) > MAX_BYTES or len(new_bytes) > MAX_BYTES:
        raise ApiError(413, "payload_too_large", "单个 PDF 不能超过 40MB")
    if not old_bytes or not new_bytes:
        raise ApiError(400, "validation_error", "打印服务商 PDF 和打印平台 PDF 都不能为空")
    _check_pdf_page_limit(old_bytes, new_bytes, settings)

    task_id = new_task_id()
    root = Path(settings.pdf_compare_dir)
    folder = root / task_id
    folder.mkdir(parents=True, exist_ok=True)
    old_path = folder / "old.pdf"
    new_path = folder / "new.pdf"
    old_path.write_bytes(old_bytes)
    new_path.write_bytes(new_bytes)

    now = _now()
    safe_old = _name(old_name)
    safe_new = _name(new_name)
    queued_payload = {
        "id": task_id,
        "status": "queued",
        "requestedDocumentType": document_type,
        "requestedLlmEnabled": llm_enabled,
        "verdict": "无法判定",
        "statement": "比对任务排队执行中...",
        "oldFile": {"name": safe_old, "size": len(old_bytes), "sha256": "", "pageCount": 0, "pdfVersion": ""},
        "newFile": {"name": safe_new, "size": len(new_bytes), "sha256": "", "pageCount": 0, "pdfVersion": ""},
        "summary": {
            "oldPageCount": 0,
            "newPageCount": 0,
            "matchedPages": 0,
            "addedPages": 0,
            "missingPages": 0,
            "splitMergeCandidates": 0,
            "diffCount": 0,
            "highRiskCount": 0,
            "reviewCount": 0,
            "coverage": {
                "text": "pending",
                "tables": "pending",
                "vectors": "pending",
                "images": "pending",
                "visual": "pending",
                "ocr": "pending",
                "qr": "pending",
                "notes": [],
            },
        },
        "pageMatches": [],
        "diffs": [],
        "limitations": [],
        "error": "",
    }
    row = PdfCompareTaskRow(
        id=task_id,
        created_at=now,
        updated_at=now,
        finished_at=None,
        status="queued",
        verdict="无法判定",
        old_file_name=safe_old,
        new_file_name=safe_new,
        old_size=len(old_bytes),
        new_size=len(new_bytes),
        old_sha256="",
        new_sha256="",
        old_path=str(old_path),
        new_path=str(new_path),
        error_message="",
        result_json=queued_payload,
        reviews_json={},
    )
    session.add(row)
    session.commit()
    _EXECUTOR.submit(_execute_queued_task, engine, settings, task_id)
    return _public(row)


def recover_interrupted_compare_tasks(session: Session) -> int:
    """Mark pdf_compare_tasks left in queued/running across process restarts as failed."""
    rows = list(
        session.scalars(
            select(PdfCompareTaskRow).where(PdfCompareTaskRow.status.in_(("queued", "running")))
        ).all()
    )
    if not rows:
        return 0
    now = _now()
    for row in rows:
        row.status = "failed"
        row.verdict = "无法判定"
        row.error_message = row.error_message or "服务重启时任务尚未完成，已标为中断失败"
        row.finished_at = row.finished_at or now
        row.updated_at = now
        payload = dict(row.result_json or {})
        payload["status"] = "failed"
        payload["verdict"] = "无法判定"
        payload["statement"] = "服务重启导致比对任务中断，不能把未完成的比对当成一致。"
        payload["error"] = row.error_message
        row.result_json = payload
    session.commit()
    return len(rows)


def cancel_task(session: Session, task_id: str) -> dict:
    if not TASK_ID.match(task_id):
        raise ApiError(400, "validation_error", "任务编号格式不正确")
    row = session.get(PdfCompareTaskRow, task_id)
    if row is None:
        raise ApiError(404, "not_found", "未找到比对任务")
    with _CANCEL_LOCK:
        _CANCELLED.add(task_id)
        active_proc = _ACTIVE_PROCS.get(task_id)
    if active_proc is not None and active_proc.is_alive():
        try:
            active_proc.kill()
        except Exception:
            pass
    if row.status in {"queued", "running"}:
        now = _now()
        row.status = "cancelled"
        row.verdict = "无法判定"
        row.finished_at = now
        row.updated_at = now
        payload = dict(row.result_json or {})
        payload["status"] = "cancelled"
        payload["verdict"] = "无法判定"
        payload["statement"] = "任务已取消，不能把未完成的比对当成一致。"
        row.result_json = payload
        session.flush()
    return _public(row)
