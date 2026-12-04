from __future__ import annotations

import io
from datetime import datetime, timezone
from pathlib import Path

import pymupdf
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings
from app.main import create_app, create_engine_from_settings
from app.models.batch import BatchJobFindingRow, BatchJobItemRow, BatchJobRow
from app.models.pdf_compare import PdfCompareTaskRow
from app.models.records import VerificationRecordRow
from app.services.batch_audit import transition_job_status
from app.services.batch_runner import run_batch
from app.services.pdf_compare.engine import compare_pdf_bytes
from app.services.pdf_compare.tables import _match_columns
from app.services.pdf_compare_store import recover_interrupted_compare_tasks
from app.services.s3_client import (
    DiskS3Storage,
    FakeS3Storage,
    collect_day_artifacts,
    collect_day_old_artifacts,
)
from app.services.schema_migrate import ensure_schema


def _make_contract_pdf(lines: list[str], *, pages: int = 1, add_hairlines: bool = False) -> bytes:
    doc = pymupdf.open()
    for p in range(pages):
        page = doc.new_page(width=595, height=842)
        y = 72
        for line in lines:
            page.insert_text((60, y), f"{line} (P{p + 1})" if pages > 1 else line, fontsize=11)
            y += 22
        if add_hairlines:
            # Horizontal and vertical 0-thickness hairlines (degenerate 1D rects).
            for hy in (140, 200, 260, 320):
                page.draw_line((50, hy), (540, hy), color=(0.2, 0.2, 0.2), width=0.283)
            for vx in (50, 280, 540):
                page.draw_line((vx, 140), (vx, 320), color=(0.2, 0.2, 0.2), width=0.283)
    data = doc.tobytes(deflate=True)
    doc.close()
    return data


def test_hairline_vector_drawings_produce_zero_false_positives_on_resave():
    orig = _make_contract_pdf(
        ["PolicyNo: 202611260001", "Amnt: 100000.00", "Clause: Standard term."],
        add_hairlines=True,
    )
    doc = pymupdf.open(stream=orig, filetype="pdf")
    resaved = doc.tobytes(garbage=1, deflate=True)
    doc.close()
    assert orig != resaved

    result = compare_pdf_bytes(
        orig,
        resaved,
        task_id="PC-HAIRLINE1",
        old_name="old.pdf",
        new_name="new.pdf",
    )
    assert result["verdict"] == "一致"
    assert result["summary"]["diffCount"] == 0


def test_hybrid_page_with_dense_native_header_and_large_image_diff_is_detected():
    def _build_hybrid(amount: str) -> bytes:
        doc = pymupdf.open()
        page = doc.new_page(width=595, height=842)
        header = (
            "INSURANCE POLICY SCHEDULE HEADER NOTICE SECTION 1.\n"
            "This page contains native vector header and footer clauses totaling over 200 characters "
            "to simulate a real contract page with an embedded scanned benefit endorsement image below.\n"
            "Policy No: 8808128324379488 | Effective Date: 2026-01-01 | Status: Active.\n"
        )
        page.insert_text((40, 50), header, fontsize=10)
        img = Image.new("RGB", (900, 700), (255, 255, 255))
        draw = ImageDraw.Draw(img)
        draw.rectangle([20, 20, 880, 680], outline=(30, 30, 30), width=4)
        draw.text((80, 120), "EMBEDDED SCANNED ENDORSEMENT", fill=(0, 0, 0))
        draw.text((80, 240), f"SUM INSURED: {amount}", fill=(0, 0, 0))
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        page.insert_image(pymupdf.Rect(40, 200, 555, 620), stream=buf.getvalue())
        page.insert_text((40, 760), "Footer: Standard Insurance Co. Ltd. Page 1 of 1.", fontsize=9)
        data = doc.tobytes(deflate=True)
        doc.close()
        return data

    old_b = _build_hybrid("100,000.00")
    new_b = _build_hybrid("500,000.00")
    res = compare_pdf_bytes(old_b, new_b, task_id="PC-HYB01", old_name="old.pdf", new_name="new.pdf")
    assert res["preflight"]["old"]["pages"][0]["needsHybridOcr"] is True
    assert res["verdict"] == "存在异常", (
        f"verdict={res['verdict']}, reasons={res.get('verdictReasons')}, "
        f"coverage={res['summary']['coverage']}, "
        f"uninspected={res['summary']['coverageCompleteness'].get('uninspectedRegions')}"
    )
    assert res["summary"]["diffCount"] >= 1


def test_identical_multipage_fast_path_succeeds_cleanly():
    raw = _make_contract_pdf(["PolicyNo: 202611260002", "Amnt: 50000.00"], pages=12)
    res = compare_pdf_bytes(
        raw,
        raw,
        task_id="PC-FAST12",
        old_name="old.pdf",
        new_name="new.pdf",
        include_page_texts=True,
    )
    assert res["verdict"] == "一致"
    assert res["summary"]["diffCount"] == 0
    assert res["summary"]["oldPageCount"] == 12
    assert len(res.get("_pageLineTexts", {}).get("old") or []) == 12


def test_table_match_columns_preserves_header_alignment_when_one_column_renamed():
    left = {
        "header": ["保单年度", "基本保额", "现金价值", "身故给付", "备注"],
        "rows": [["1", "100000", "5000", "100000", "-"]],
    }
    right = {
        "header": ["保单年度", "现金价值", "新增说明列", "身故给付", "备注"],
        "rows": [["1", "5000", "无", "100000", "-"]],
    }
    pairs, missing, added, order_changed = _match_columns(left, right)
    assert (0, 0) in pairs
    assert (2, 1) in pairs
    assert (3, 3) in pairs
    assert (4, 4) in pairs
    assert missing == [1]
    assert added == [2]
    assert order_changed is False


def test_dual_s3_collect_day_artifacts_excludes_nested_old_prefix():
    settings = Settings(s3_new_pdf_root="pdf/", s3_old_pdf_root="pdf/old/")
    storage = FakeS3Storage(prefix="print-verify/", configured=True)
    storage.put("pdf/202611260001.pdf", b"%PDF-1.4 new")
    storage.put("pdf/old/202611260002.pdf", b"%PDF-1.4 old-only")
    new_arts = collect_day_artifacts(storage, settings, "2026/11/26")
    old_arts = collect_day_old_artifacts(storage, settings.resolved_old_s3_root, "2026/11/26")
    assert [a.key for a in new_arts] == ["pdf/202611260001.pdf"]
    assert [a.key for a in old_arts] == ["pdf/old/202611260002.pdf"]


def test_concurrent_batch_sqlite_zero_lock_errors_and_no_false_fail_on_identical(tmp_path: Path):
    db_path = tmp_path / "concurrent_batch.db"
    old_dir = tmp_path / "old"
    old_dir.mkdir()
    settings = Settings(
        database_url=f"sqlite+pysqlite:///{db_path.as_posix()}",
        batch_pipeline_mode="legacy_s3_local",
        old_contract_dir=str(old_dir),
        evidence_dir=str(tmp_path / "evidence"),
        pdf_compare_dir=str(tmp_path / "pdf-compare"),
        batch_tmp_dir=str(tmp_path / "batch-tmp"),
        batch_concurrency=3,
        s3_prefix="print-verify/",
        s3_new_pdf_root="pdf/",
        s3_old_pdf_root="pdf/old/",
    )
    engine = create_engine_from_settings(settings)
    ensure_schema(engine)
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

    # Contract lacking PrtNo and AppntBankAccNo (like real electronic policies)
    p_base = _make_contract_pdf(
        [
            "PolicyNo: 8808128324379488",
            "AppntName: TestUser",
            "Amnt: 100000.00",
            "Clause: Standard policy terms apply.",
        ]
    )
    p_mut = _make_contract_pdf(
        [
            "PolicyNo: 8808128324379499",
            "AppntName: TestUser",
            "Amnt: 250000.00",
            "Clause: Standard policy terms apply.",
        ]
    )

    storage = FakeS3Storage(prefix="print-verify/", configured=True)
    for idx, pol in enumerate(("8808128324379481", "8808128324379482", "8808128324379483")):
        (old_dir / f"{pol}.pdf").write_bytes(p_base)
        storage.put(f"pdf/2026/11/26/09/{pol}.pdf", p_base)
    # 1 mutated contract
    pol_mut = "8808128324379499"
    (old_dir / f"{pol_mut}.pdf").write_bytes(p_base)
    storage.put(f"pdf/2026/11/26/09/{pol_mut}.pdf", p_mut)
    # 1 corrupted contract
    pol_bad = "8808128329999999"
    (old_dir / f"{pol_bad}.pdf").write_bytes(p_base)
    storage.put(f"pdf/2026/11/26/09/{pol_bad}.pdf", b"CORRUPTED_NOT_A_PDF_" * 5)

    with factory() as session:
        job = run_batch(
            session,
            storage,
            settings,
            trigger="MANUAL",
            prefix="2026/11/26",
            session_factory=factory,
            actor="concurrent-test",
            wait_for_completion=True,
        )
        items = list(
            session.scalars(
                select(BatchJobItemRow).where(BatchJobItemRow.job_id == job.id).order_by(BatchJobItemRow.policy_no)
            ).all()
        )
        by_pol = {it.policy_no: it for it in items}
        assert job.status == "COMPLETED_WITH_ERRORS"
        assert job.success_items == 4
        assert job.failed_items == 1
        for pol in ("8808128324379481", "8808128324379482", "8808128324379483"):
            assert by_pol[pol].status == "SUCCESS"
            assert by_pol[pol].outcome == "PASS"
            assert by_pol[pol].diff_count == 0
        assert by_pol[pol_mut].status == "SUCCESS"
        assert by_pol[pol_mut].outcome == "FAIL"
        assert by_pol[pol_mut].diff_count > 0
        rec_mut = session.get(VerificationRecordRow, by_pol[pol_mut].verification_record_id)
        assert rec_mut is not None
        assert by_pol[pol_mut].diff_count == (rec_mut.stats or {}).get("diffCount")
        assert by_pol[pol_bad].status == "FAILED"
        assert "database is locked" not in (by_pol[pol_bad].error_message or "")
    engine.dispose()


def test_mid_flight_cancellation_transitions_cleanly_and_restores_s3_work_file(tmp_path: Path):
    db_path = tmp_path / "cancel.db"
    old_dir = tmp_path / "old"
    old_dir.mkdir()
    settings = Settings(
        database_url=f"sqlite+pysqlite:///{db_path.as_posix()}",
        batch_pipeline_mode="legacy_s3_local",
        old_contract_dir=str(old_dir),
        evidence_dir=str(tmp_path / "evidence"),
        pdf_compare_dir=str(tmp_path / "pdf-compare"),
        batch_tmp_dir=str(tmp_path / "batch-tmp"),
        batch_concurrency=1,
        s3_prefix="print-verify/",
        s3_new_pdf_root="pdf/",
    )
    engine = create_engine_from_settings(settings)
    ensure_schema(engine)
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

    pdf_ok = _make_contract_pdf(["PolicyNo: 8808128321111111", "Amnt: 10000.00"])
    (old_dir / "8808128321111111.pdf").write_bytes(pdf_ok)
    (old_dir / "8808128322222222.pdf").write_bytes(pdf_ok)

    class CancelDuringDownloadS3(FakeS3Storage):
        def __init__(self, target_factory, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self._factory = target_factory
            self._triggered = False

        def download(self, key: str, dest: Path) -> None:
            super().download(key, dest)
            if not self._triggered and key.endswith(".pdf"):
                self._triggered = True
                with self._factory() as s:
                    j = s.scalars(select(BatchJobRow).where(BatchJobRow.status == "RUNNING")).first()
                    if j is not None:
                        transition_job_status(j, "CANCELLING")
                        s.commit()

    storage = CancelDuringDownloadS3(factory, prefix="pdf-verify/", configured=True)
    key1 = "pdf/2026/11/26/09/8808128321111111.pdf"
    key2 = "pdf/2026/11/26/09/8808128322222222.pdf"
    storage.put(key1, pdf_ok)
    storage.put(key2, pdf_ok)

    with factory() as session:
        job = run_batch(
            session,
            storage,
            settings,
            trigger="MANUAL",
            prefix="2026/11/26",
            session_factory=factory,
            actor="cancel-test",
            wait_for_completion=True,
        )
        items = list(
            session.scalars(
                select(BatchJobItemRow).where(BatchJobItemRow.job_id == job.id).order_by(BatchJobItemRow.policy_no)
            ).all()
        )
        assert job.status == "CANCELLED"
        assert job.failed_items == 0
        assert job.skipped_items == 2
        assert all(it.status == "SKIPPED" and it.skip_reason == "CANCELLED" for it in items)
        # Crucially, both inbound files are preserved (item 1 rolled back from work/!).
        assert storage.exists(key1)
        assert storage.exists(key2)
    engine.dispose()


def test_overlapping_active_batch_returns_409_and_compare_task_restart_recovery(tmp_path: Path):
    settings = Settings(
        database_url=f"sqlite+pysqlite:///{(tmp_path / 'overlap.db').as_posix()}",
        batch_pipeline_mode="legacy_s3_local",
        static_dir=str(tmp_path / "no-dist"),
        old_contract_dir=str(tmp_path / "old"),
        batch_schedule_enabled=False,
        s3_prefix="print-verify/",
        s3_new_pdf_root="ppf/new/",
    )
    app = create_app(settings)
    app.state.s3_storage = FakeS3Storage(prefix="print-verify/", configured=True)

    with TestClient(app) as client:
        factory = sessionmaker(bind=app.state.engine, autoflush=False, autocommit=False)
        now = datetime.now(timezone.utc)
        with factory() as s:
            s.add(
                BatchJobRow(
                    id="BJ-ACTIVE-1",
                    created_at=now,
                    updated_at=now,
                    started_at=now,
                    trigger="MANUAL",
                    status="RUNNING",
                    s3_prefix="ppf/new/2026/11/26/",
                )
            )
            s.add(
                PdfCompareTaskRow(
                    id="PC-ORPHAN01",
                    created_at=now,
                    updated_at=now,
                    finished_at=None,
                    status="running",
                    verdict="无法判定",
                    old_file_name="old.pdf",
                    new_file_name="new.pdf",
                    old_size=100,
                    new_size=100,
                    old_sha256="",
                    new_sha256="",
                    old_path="",
                    new_path="",
                    error_message="",
                    result_json={"id": "PC-ORPHAN01", "status": "running"},
                    reviews_json={},
                )
            )
            s.commit()

        # Overlapping manual run on the same prefix must be rejected with 409
        res = client.post("/api/v1/batch/jobs", json={"prefix": "ppf/new/2026/11/26/"})
        assert res.status_code == 409
        assert res.json()["error"]["code"] == "batch_already_running"

        # Startup recovery helper marks orphaned queued/running compare tasks as failed
        with factory() as s:
            recovered = recover_interrupted_compare_tasks(s)
            assert recovered == 1
            row = s.get(PdfCompareTaskRow, "PC-ORPHAN01")
            assert row is not None
            assert row.status == "failed"
            assert row.verdict == "无法判定"


def test_process_pool_executor_runs_contracts_in_isolated_subprocesses_and_hard_kills_timeout(
    tmp_path: Path, monkeypatch
):
    db_path = tmp_path / "proc_pool.db"
    old_dir = tmp_path / "old"
    old_dir.mkdir()
    s3_root = tmp_path / "disk_s3"
    settings = Settings(
        database_url=f"sqlite+pysqlite:///{db_path.as_posix()}",
        batch_pipeline_mode="legacy_s3_local",
        old_contract_dir=str(old_dir),
        evidence_dir=str(tmp_path / "evidence"),
        pdf_compare_dir=str(tmp_path / "pdf-compare"),
        batch_tmp_dir=str(tmp_path / "batch-tmp"),
        batch_concurrency=2,
        batch_executor_mode="process",
        batch_worker_max_tasks_per_child=2,
        # Timeout includes cold Windows spawn. The hung contract sleeps 60s, so 15s
        # still proves the hard kill while a sibling restarted with the pool can import
        # and finish a real compare.
        batch_item_timeout_seconds=15,
        s3_prefix="print-verify/",
        s3_new_pdf_root="pdf/",
    )
    engine = create_engine_from_settings(settings)
    ensure_schema(engine)
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    storage = DiskS3Storage(s3_root, prefix="print-verify/", configured=True)

    p_ok = _make_contract_pdf(
        [
            "PolicyNo: 8808128327770001",
            "AppntName: IsolatedProcUser",
            "Amnt: 120000.00",
        ]
    )
    pol_hang = "8808128327770001"
    pol_good1 = "8808128327770002"
    pol_good2 = "8808128327770003"
    for pol in (pol_hang, pol_good1, pol_good2):
        (old_dir / f"{pol}.pdf").write_bytes(p_ok)
        storage.put(f"pdf/2026/11/27/09/{pol}.pdf", p_ok)

    # Force pol_hang to sleep 60s inside child OS process; parent must hard-kill at the item timeout.
    monkeypatch.setenv("BATCH_TEST_HANG_POLICY", pol_hang)

    import time as _time

    t0 = _time.monotonic()
    with factory() as session:
        job = run_batch(
            session,
            storage,
            settings,
            trigger="MANUAL",
            prefix="2026/11/27",
            session_factory=factory,
            actor="proc-pool-test",
            wait_for_completion=True,
        )
        elapsed = _time.monotonic() - t0
        items = list(
            session.scalars(
                select(BatchJobItemRow)
                .where(BatchJobItemRow.job_id == job.id)
                .order_by(BatchJobItemRow.policy_no)
            ).all()
        )
        by_pol = {it.policy_no: it for it in items}
        assert elapsed < 50.0, f"hard-kill took too long: {elapsed:.2f}s"
        assert job.status == "COMPLETED_WITH_ERRORS"
        assert job.success_items == 2
        assert job.failed_items == 1
        assert by_pol[pol_hang].status == "FAILED"
        assert "子进程超时" in (by_pol[pol_hang].error_message or "")
        assert by_pol[pol_good1].status == "SUCCESS"
        assert by_pol[pol_good1].outcome == "PASS"
        assert by_pol[pol_good2].status == "SUCCESS"
        assert by_pol[pol_good2].outcome == "PASS"
    engine.dispose()


def test_sqlite_to_mysql_migration_helper_is_idempotent(tmp_path: Path):
    import importlib.util
    import sys

    root = Path(__file__).resolve().parents[2]
    spec = importlib.util.spec_from_file_location(
        "migrate_sqlite_to_mysql", root / "scripts" / "migrate_sqlite_to_mysql.py"
    )
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules["migrate_sqlite_to_mysql"] = mod
    spec.loader.exec_module(mod)

    src_db = tmp_path / "src.db"
    dst_db = tmp_path / "dst.db"
    src_app = create_app(
        Settings(
            database_url=f"sqlite+pysqlite:///{src_db.as_posix()}",
            static_dir=str(tmp_path / "no-dist"),
            batch_schedule_enabled=False,
        )
    )
    with TestClient(src_app):
        pass
    src_app.state.engine.dispose()

    dst_url = f"sqlite+pysqlite:///{dst_db.as_posix()}"
    dry_counts = mod.migrate_sqlite_to_target(src_db, dst_url, dry_run=True)
    assert dry_counts["users"] >= 1
    assert dry_counts["roadmap_entries"] >= 10
    assert not dst_db.exists()

    first_counts = mod.migrate_sqlite_to_target(
        src_db, dst_url, dry_run=False, allow_non_mysql=True
    )
    second_counts = mod.migrate_sqlite_to_target(
        src_db, dst_url, dry_run=False, allow_non_mysql=True
    )
    assert first_counts == second_counts
    assert first_counts["roadmap_entries"] >= 10
