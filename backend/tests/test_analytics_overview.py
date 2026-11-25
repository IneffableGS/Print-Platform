from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings
from app.main import create_app
from app.models.batch import BatchJobItemRow, BatchJobRow
from app.models.records import VerificationRecordRow


def test_analytics_overview_empty_database_returns_zero_state():
    app = create_app(Settings(database_url="sqlite+pysqlite:///:memory:"))
    with TestClient(app) as client:
        res = client.get("/api/v1/analytics/overview")
        assert res.status_code == 200
        body = res.json()["data"]
        assert body["overall"]["totalCount"] == 0
        assert body["overall"]["passCount"] == 0
        assert body["overall"]["passRate"] == 0.0
        assert body["overall"]["blockerCount"] == 0
        assert body["overall"]["majorCount"] == 0
        assert body["overall"]["minorCount"] == 0
        assert body["by_source"]["manual"]["totalCount"] == 0
        assert body["by_source"]["batch"]["totalCount"] == 0
        assert body["top_defect_fields"] == []
        assert body["trends"] == []
        assert body["batch_summary"]["totalJobs"] == 0
        assert body["batch_summary"]["pairedSuccessItems"] == 0
        assert body["batch_summary"]["skippedUnpairedItems"] == 0


def test_analytics_overview_dual_track_dedup_days_soft_delete_and_batch_summary():
    app = create_app(Settings(database_url="sqlite+pysqlite:///:memory:"))
    with TestClient(app) as client:
        now = datetime.now(timezone.utc)
        old_day = now - timedelta(days=15)

        session_factory = sessionmaker(bind=app.state.engine, expire_on_commit=False)
        with session_factory() as session:
            # 1) POL-M1 Round 1 (FAIL / BLOCKER, 2 days ago) -> overridden by Round 2 (PASS, today) when dedup_by_contract=True
            r_m1_r1 = VerificationRecordRow(
                id="VR-20261122-0001",
                created_at=now - timedelta(days=2),
                updated_at=now - timedelta(days=2),
                policy_no="POL-M1",
                prt_no="PRT-M1",
                product_name="瑞众终身寿险",
                applicant_name="张三",
                mode="THREE_WAY_REAL",
                verdict="FAIL",
                reviewer="王复核",
                notes="round 1 fail",
                source="MANUAL",
                verify_engine="rule_fallback",
                round_no=1,
                previous_record_id=None,
                stats={"totalChecks": 5, "matchedCount": 4, "diffCount": 1, "blockerCount": 1, "majorCount": 0, "minorCount": 0},
                vision_models_used=[],
                checks_snapshot=[
                    {
                        "fieldKey": "Amnt",
                        "fieldLabel": "基本保险金额",
                        "oldPdfValue": "100000",
                        "newPdfValue": "200000",
                        "status": "BOTH_DIFF",
                    }
                ],
                compare_diffs_snapshot=[],
                top_diffs_summary=[],
            )
            r_m1_r2 = VerificationRecordRow(
                id="VR-20261124-0002",
                created_at=now - timedelta(hours=3),
                updated_at=now - timedelta(hours=3),
                policy_no="POL-M1",
                prt_no="PRT-M1",
                product_name="瑞众终身寿险",
                applicant_name="张三",
                mode="THREE_WAY_REAL",
                verdict="PASS",
                reviewer="王复核",
                notes="round 2 fixed",
                source="MANUAL",
                verify_engine="ai_final",
                round_no=2,
                previous_record_id="VR-20261122-0001",
                stats={"totalChecks": 5, "matchedCount": 5, "diffCount": 0, "blockerCount": 0, "majorCount": 0, "minorCount": 0},
                vision_models_used=["AI 基座终验"],
                checks_snapshot=[],
                compare_diffs_snapshot=[],
                top_diffs_summary=[],
            )

            # 2) POL-M2 Manual MAJOR defect (non-core check diff)
            r_m2 = VerificationRecordRow(
                id="VR-20261124-0003",
                created_at=now - timedelta(hours=2),
                updated_at=now - timedelta(hours=2),
                policy_no="POL-M2",
                prt_no="PRT-M2",
                product_name="瑞众年金险",
                applicant_name="李四",
                mode="THREE_WAY_REAL",
                verdict="PENDING_RETEST",
                reviewer="王复核",
                notes="major diff",
                source="MANUAL",
                verify_engine="local_ocr_preview",
                round_no=1,
                previous_record_id=None,
                stats={"totalChecks": 5, "matchedCount": 4, "diffCount": 1, "blockerCount": 0, "majorCount": 1, "minorCount": 0},
                vision_models_used=[],
                checks_snapshot=[
                    {
                        "fieldKey": "AgentName",
                        "fieldLabel": "服务人员姓名",
                        "oldPdfValue": "甲",
                        "newPdfValue": "乙",
                        "status": "OLD_PLATFORM_DIFF",
                    }
                ],
                compare_diffs_snapshot=[],
                top_diffs_summary=[],
            )

            # 3) POL-B1 Batch S3 BLOCKER defect
            r_b1 = VerificationRecordRow(
                id="VR-20261124-0004",
                created_at=now - timedelta(hours=1),
                updated_at=now - timedelta(hours=1),
                policy_no="POL-B1",
                prt_no="PRT-B1",
                product_name="瑞众重疾险",
                applicant_name="赵五",
                mode="THREE_WAY_REAL",
                verdict="FAIL",
                reviewer="batch",
                notes="batch blocker",
                source="BATCH_S3",
                verify_engine="ai_final",
                round_no=1,
                previous_record_id=None,
                stats={"totalChecks": 6, "matchedCount": 4, "diffCount": 2, "blockerCount": 1, "majorCount": 1, "minorCount": 0},
                vision_models_used=["AI 基座终验"],
                checks_snapshot=[
                    {
                        "fieldKey": "Amnt",
                        "fieldLabel": "基本保险金额",
                        "oldPdfValue": "300000",
                        "newPdfValue": "500000",
                        "status": "NEW_PLATFORM_ERR",
                    },
                    {
                        "fieldKey": "AgentName",
                        "fieldLabel": "服务人员姓名",
                        "oldPdfValue": "丙",
                        "newPdfValue": "丁",
                        "status": "BOTH_DIFF",
                    },
                ],
                compare_diffs_snapshot=[],
                top_diffs_summary=[],
            )

            # 4) POL-B2 Batch S3 MINOR defect (15 days ago -> outside days=7 window)
            r_b2_old = VerificationRecordRow(
                id="VR-20261109-0005",
                created_at=old_day,
                updated_at=old_day,
                policy_no="POL-B2",
                prt_no="PRT-B2",
                product_name="瑞众医疗险",
                applicant_name="孙六",
                mode="THREE_WAY_REAL",
                verdict="PENDING_RETEST",
                reviewer="batch",
                notes="batch minor",
                source="BATCH_S3",
                verify_engine="rule_fallback",
                round_no=1,
                previous_record_id=None,
                stats={"totalChecks": 5, "matchedCount": 5, "diffCount": 1, "blockerCount": 0, "majorCount": 0, "minorCount": 1},
                vision_models_used=[],
                checks_snapshot=[],
                compare_diffs_snapshot=[
                    {
                        "id": "D-1",
                        "diffType": "layout",
                        "risk": "low",
                        "fieldKey": "LayoutShift",
                        "fieldLabel": "页脚边距偏移",
                        "oldText": "",
                        "newText": "",
                    }
                ],
                top_diffs_summary=[],
            )

            # 5) POL-DEL Soft-deleted record -> must be excluded from all stats
            r_deleted = VerificationRecordRow(
                id="VR-20261124-0006",
                created_at=now,
                updated_at=now,
                policy_no="POL-DEL",
                prt_no="PRT-DEL",
                product_name="已删险种",
                applicant_name="周七",
                mode="THREE_WAY_REAL",
                verdict="FAIL",
                reviewer="王复核",
                notes="deleted",
                source="MANUAL",
                verify_engine="rule_fallback",
                deleted_at=now,
                deleted_by="王复核",
                round_no=1,
                previous_record_id=None,
                stats={"totalChecks": 5, "matchedCount": 0, "diffCount": 5, "blockerCount": 5, "majorCount": 0, "minorCount": 0},
                vision_models_used=[],
                checks_snapshot=[],
                compare_diffs_snapshot=[],
                top_diffs_summary=[],
            )

            # Batch jobs & items
            job_ok = BatchJobRow(
                id="BJ-001",
                created_at=now - timedelta(hours=2),
                updated_at=now - timedelta(hours=2),
                trigger="MANUAL",
                status="COMPLETED",
                total_items=2,
                success_items=1,
                skipped_items=1,
                failed_items=0,
            )
            job_int = BatchJobRow(
                id="BJ-002",
                created_at=now - timedelta(hours=1),
                updated_at=now - timedelta(hours=1),
                trigger="SCHEDULE",
                status="INTERRUPTED",
                total_items=1,
                success_items=0,
                skipped_items=0,
                failed_items=0,
            )
            job_fail = BatchJobRow(
                id="BJ-003",
                created_at=old_day,
                updated_at=old_day,
                trigger="MANUAL",
                status="FAILED",
                total_items=1,
                success_items=0,
                skipped_items=0,
                failed_items=1,
            )
            item_paired = BatchJobItemRow(
                id="BI-001",
                job_id="BJ-001",
                policy_no="POL-B1",
                status="SUCCESS",
                pairing_state="PAIRED",
                created_at=now - timedelta(hours=2),
                updated_at=now - timedelta(hours=2),
            )
            item_skipped = BatchJobItemRow(
                id="BI-002",
                job_id="BJ-001",
                policy_no="POL-SKIP",
                status="SKIPPED",
                pairing_state="WAITING_PAIR",
                created_at=now - timedelta(hours=2),
                updated_at=now - timedelta(hours=2),
            )
            item_failed = BatchJobItemRow(
                id="BI-003",
                job_id="BJ-003",
                policy_no="POL-FAIL",
                status="FAILED",
                pairing_state="PAIRED",
                created_at=old_day,
                updated_at=old_day,
            )

            session.add_all(
                [
                    r_m1_r1,
                    r_m1_r2,
                    r_m2,
                    r_b1,
                    r_b2_old,
                    r_deleted,
                    job_ok,
                    job_int,
                    job_fail,
                ]
            )
            session.flush()
            session.add_all(
                [
                    item_paired,
                    item_skipped,
                    item_failed,
                ]
            )
            session.commit()

        # Case A: dedup_by_contract=True (default), all history
        # Active contracts: POL-M1 (PASS, manual), POL-M2 (MAJOR, manual), POL-B1 (BLOCKER, batch), POL-B2 (MINOR, batch)
        res_dedup = client.get("/api/v1/analytics/overview?dedup_by_contract=true")
        assert res_dedup.status_code == 200
        d = res_dedup.json()["data"]
        assert d["overall"]["totalCount"] == 4
        assert d["overall"]["passCount"] == 1
        assert d["overall"]["passRate"] == 25.0
        assert d["overall"]["blockerCount"] == 1
        assert d["overall"]["majorCount"] == 1
        assert d["overall"]["minorCount"] == 1

        # Manual track (POL-M1 PASS + POL-M2 MAJOR)
        manual = d["by_source"]["manual"]
        assert manual["totalCount"] == 2
        assert manual["passCount"] == 1
        assert manual["passRate"] == 50.0
        assert manual["blockerCount"] == 0
        assert manual["majorCount"] == 1
        assert manual["minorCount"] == 0
        assert manual["engineBreakdown"]["aiFinalCount"] == 1
        assert manual["engineBreakdown"]["localOcrCount"] == 1

        # Batch track (POL-B1 BLOCKER + POL-B2 MINOR)
        batch = d["by_source"]["batch"]
        assert batch["totalCount"] == 2
        assert batch["passCount"] == 0
        assert batch["blockerCount"] == 1
        assert batch["majorCount"] == 0
        assert batch["minorCount"] == 1
        assert batch["engineBreakdown"]["aiFinalCount"] == 1
        assert batch["engineBreakdown"]["ruleFallbackCount"] == 1

        # Top defect fields under dedup=True: AgentName (2: manual 1, batch 1), Amnt (1: batch 1), 页脚边距偏移 (1: batch 1)
        top_fields = {item["fieldLabel"]: item for item in d["top_defect_fields"]}
        assert top_fields["服务人员姓名"]["totalCount"] == 2
        assert top_fields["服务人员姓名"]["manualCount"] == 1
        assert top_fields["服务人员姓名"]["batchCount"] == 1
        assert top_fields["基本保险金额"]["totalCount"] == 1
        assert top_fields["基本保险金额"]["manualCount"] == 0
        assert top_fields["基本保险金额"]["batchCount"] == 1

        # Batch summary (all history)
        bs = d["batch_summary"]
        assert bs["totalJobs"] == 3
        assert bs["completedJobs"] == 1
        assert bs["interruptedJobs"] == 1
        assert bs["failedJobs"] == 1
        assert bs["pairedSuccessItems"] == 1
        assert bs["skippedUnpairedItems"] == 1
        assert bs["waitingPairItems"] == 1

        # Case B: dedup_by_contract=False -> includes POL-M1 Round 1 (FAIL/BLOCKER), totalCount becomes 5
        res_all = client.get("/api/v1/analytics/overview?dedup_by_contract=false")
        assert res_all.status_code == 200
        d_all = res_all.json()["data"]
        assert d_all["overall"]["totalCount"] == 5
        assert d_all["overall"]["blockerCount"] == 2
        assert d_all["by_source"]["manual"]["totalCount"] == 3
        assert d_all["by_source"]["manual"]["blockerCount"] == 1
        top_all = {item["fieldLabel"]: item for item in d_all["top_defect_fields"]}
        assert top_all["基本保险金额"]["totalCount"] == 2
        assert top_all["基本保险金额"]["manualCount"] == 1
        assert top_all["基本保险金额"]["batchCount"] == 1

        # Case C: days=7 -> excludes POL-B2 (15 days ago) and job_fail (15 days ago)
        res_7d = client.get("/api/v1/analytics/overview?days=7&dedup_by_contract=true")
        assert res_7d.status_code == 200
        d_7d = res_7d.json()["data"]
        assert d_7d["overall"]["totalCount"] == 3
        assert d_7d["by_source"]["batch"]["totalCount"] == 1
        assert d_7d["batch_summary"]["totalJobs"] == 2
        assert d_7d["batch_summary"]["failedJobs"] == 0
