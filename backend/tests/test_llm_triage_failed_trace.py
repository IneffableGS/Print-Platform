"""The real HTTP boundary records upstream failures from both consumers."""

from app.services.final_verify import final_verify_with_ai
from app.services.pdf_compare.llm_triage import run_batch_llm_assist
from tests.test_model_scene import business, matrix, scene_server, assert_matrix_http


def test_saved_policy_with_missing_core_rows_cannot_pass():
    only_check = {"fieldKey": "ContNo", "status": "MATCH", "oldPdfValue": "POL000001", "newPdfValue": "POL000001"}
    coverage = dict.fromkeys(("text", "tables", "vectors", "images", "visual", "objects", "qr", "ocr", "integrity"), "verified")
    final = final_verify_with_ai(
        checks_snapshot=[only_check],
        comparison={"verdictCode": "CONSISTENT", "documentType": "policy_contract",
                    "summary": {"coverage": coverage}, "coreChecks": [only_check]},
    )
    assert final["verdict"] == "PENDING_RETEST"
    assert not final["aiUsed"]


def test_comparison_and_final_verify_keep_real_failed_traces(scene_server):
    state, events = scene_server
    state["behavior"] = "500"
    row = vars(matrix().rows[0])
    result = run_batch_llm_assist([], policy_id="policy_contract", core_checks=[row])
    assert result["status"] == "degraded_error"
    assert result["aiCalls"][0]["errorCode"] == "http_500"
    assert result["aiCalls"][0]["requestAttempts"] == 2
    final = final_verify_with_ai(
        checks_snapshot=[row], comparison={
            "verdictCode": "HAS_DIFFERENCES", "documentType": "policy_contract", "coreChecks": [row],
        },
    )
    assert final["verdict"] == "FAIL"
    assert not final["aiUsed"]
    assert final["aiTrace"]["errorCode"] == "http_500"
    assert final["aiTrace"]["requestAttempts"] == 2
    assert len(business(events)) == 4
    for event in business(events):
        assert assert_matrix_http(event)["checks"] == [row]
