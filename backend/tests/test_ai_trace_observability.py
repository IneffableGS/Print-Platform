from __future__ import annotations

import json
import logging
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import importlib.util
import types

from app.services import final_verify, model_scene

try:
    from app.services.pdf_compare import llm_triage
except ModuleNotFoundError:
    # Allow running pure-Python AI trace tests in environments without cv2/pymupdf
    _pkg = sys.modules.setdefault("app.services.pdf_compare", types.ModuleType("app.services.pdf_compare"))
    _pkg.__path__ = [str(BACKEND_DIR / "app" / "services" / "pdf_compare")]
    _spec = importlib.util.spec_from_file_location(
        "app.services.pdf_compare.llm_triage",
        BACKEND_DIR / "app" / "services" / "pdf_compare" / "llm_triage.py",
    )
    assert _spec is not None and _spec.loader is not None
    llm_triage = importlib.util.module_from_spec(_spec)
    sys.modules["app.services.pdf_compare.llm_triage"] = llm_triage
    _spec.loader.exec_module(llm_triage)


class TestModelSceneTraceAndRedaction(unittest.TestCase):
    def setUp(self) -> None:
        self._env_backup = dict(os.environ)
        os.environ.update(
            {
                "MODEL_BASE_URL": "https://internal-ai.example.com/api/domain/call/",
                "MODEL_TOKEN_URL": "https://internal-ai.example.com/api/getToken",
                "MODEL_VERSION": "1.0",
                "MODEL_APP_ID": "test-app",
                "MODEL_CLIENT_KEY": "KEY_SUPER_SECRET_123",
                "MODEL_CLIENT_SEC": "SEC_ULTRA_SECRET_999",
                "MODEL_DOMAIN_AUDIT": "audit_scene_v1",
                "MODEL_LOG_RAW_IO": "1",
            }
        )
        model_scene.clear_token_cache()

    def tearDown(self) -> None:
        os.environ.clear()
        os.environ.update(self._env_backup)
        model_scene.clear_token_cache()

    def test_complete_with_trace_redacts_secrets_and_logs(self) -> None:
        def fake_post(url: str, body: dict, headers: dict) -> dict:
            if "getToken" in url:
                return {"code": 1, "data": {"token": "TOK_LIVE_SECRET_XYZ", "ttl": 3600}}
            return {
                "code": 1,
                "data": {
                    "content": '{"summary":"核验完成，泄露检测 SEC_ULTRA_SECRET_999 与 TOK_LIVE_SECRET_XYZ"}'
                },
            }

        with mock.patch.object(model_scene, "_post", side_effect=fake_post):
            with self.assertLogs(model_scene.logger.name, level=logging.INFO) as log_cm:
                with model_scene.capture_ai_traces() as captured:
                    raw, trace = model_scene.complete_with_trace(
                        "系统指令",
                        [{"type": "text", "text": "请求携带 KEY_SUPER_SECRET_123 与正文"}],
                        task="audit",
                        title="单元测试调用",
                        purpose="llm_triage",
                    )

        self.assertIn("核验完成", raw)
        self.assertEqual(len(captured), 1)
        self.assertTrue(trace["ok"])
        self.assertEqual(trace["purpose"], "llm_triage")
        self.assertEqual(trace["sceneDomain"], "audit_scene_v1")
        self.assertNotIn("KEY_SUPER_SECRET_123", trace["requestPreview"])
        self.assertNotIn("SEC_ULTRA_SECRET_999", trace["rawResponse"])
        self.assertNotIn("TOK_LIVE_SECRET_XYZ", trace["rawResponse"])
        self.assertIn("***", trace["requestPreview"])
        self.assertIn("***", trace["rawResponse"])

        joined_logs = "\n".join(log_cm.output)
        self.assertIn("[AI_SCENE_TRACE]", joined_logs)
        self.assertNotIn("KEY_SUPER_SECRET_123", joined_logs)
        self.assertNotIn("SEC_ULTRA_SECRET_999", joined_logs)
        self.assertNotIn("TOK_LIVE_SECRET_XYZ", joined_logs)

    def test_complete_with_trace_records_error_trace(self) -> None:
        def fake_post(url: str, body: dict, headers: dict) -> dict:
            if "getToken" in url:
                return {"code": 1, "data": {"token": "TOK_LIVE_SECRET_XYZ", "ttl": 3600}}
            return {"code": 500, "message": "业务异常 SEC_ULTRA_SECRET_999"}

        with mock.patch.object(model_scene, "_post", side_effect=fake_post):
            with self.assertRaises(model_scene.ModelSceneError) as exc_ctx:
                model_scene.complete_with_trace(
                    "",
                    [{"type": "text", "text": "测试失败调用"}],
                    task="audit",
                    title="错误追踪",
                    purpose="final_verify",
                )

        trace = getattr(exc_ctx.exception, "ai_trace", None)
        self.assertIsInstance(trace, dict)
        assert isinstance(trace, dict)
        self.assertFalse(trace["ok"])
        self.assertEqual(trace["purpose"], "final_verify")
        self.assertNotIn("SEC_ULTRA_SECRET_999", trace["error"])


class TestLlmTriageRawTrace(unittest.TestCase):
    def test_run_batch_llm_assist_attaches_raw_trace_on_success_and_error(self) -> None:
        diffs = [
            {
                "id": "d-1",
                "diffType": "text",
                "risk": "medium",
                "oldPage": 1,
                "newPage": 1,
                "oldText": "保险期间为二十年",
                "newText": "保险期间为三十年",
            }
        ]
        old_doc = {"pages": [{"pageNumber": 1, "lineText": "保险期间为二十年"}]}
        new_doc = {"pages": [{"pageNumber": 1, "lineText": "保险期间为三十年"}]}

        raw_json = json.dumps(
            {
                "summary": "保险期间表述存在实质变化",
                "clusters": [
                    {
                        "clusterId": "C1",
                        "theme": "保险期间变更",
                        "diffIds": ["d-1"],
                        "explanation": "二十年变更为三十年",
                    }
                ],
                "diffNotes": {"d-1": "关键保障期限变化"},
                "suggestions": [],
                "conflicts": [],
            },
            ensure_ascii=False,
        )

        with mock.patch.object(model_scene, "configured", return_value=True):
            with mock.patch.object(
                model_scene,
                "complete_with_trace",
                return_value=(
                    raw_json,
                    {
                        "callId": "ai_test_1",
                        "purpose": "llm_triage",
                        "task": "audit",
                        "sceneDomain": "audit_scene",
                        "sceneVersion": "1.0",
                        "model": "GLM-5.3-Flash",
                        "title": "triage",
                        "calledAt": "2026-12-08T00:00:00Z",
                        "elapsedMs": 123.4,
                        "ok": True,
                        "error": "",
                        "promptChars": 200,
                        "requestPreview": "PROMPT_PREVIEW_DATA",
                        "responseChars": len(raw_json),
                        "rawResponse": raw_json,
                    },
                ),
            ):
                res = llm_triage.run_batch_llm_assist(
                    diffs,
                    policy_id="generic_doc",
                    old_doc=old_doc,
                    new_doc=new_doc,
                    config={"enabled": True, "maxRetries": 0, "timeoutSeconds": 5.0},
                )

        self.assertEqual(res["status"], "completed")
        self.assertEqual(res["summary"], "保险期间表述存在实质变化")
        self.assertEqual(res["rawRequest"], "PROMPT_PREVIEW_DATA")
        self.assertEqual(res["rawResponse"], raw_json)
        self.assertEqual(len(res["aiCalls"]), 1)
        self.assertEqual(res["aiCalls"][0]["callId"], "ai_test_1")

        # Malformed JSON must degrade safely while retaining rawResponse
        with mock.patch.object(model_scene, "configured", return_value=True):
            with mock.patch.object(
                model_scene,
                "complete_with_trace",
                return_value=(
                    "NOT_VALID_JSON_BODY",
                    {
                        "callId": "ai_test_bad",
                        "purpose": "llm_triage",
                        "task": "audit",
                        "sceneDomain": "audit_scene",
                        "sceneVersion": "1.0",
                        "model": "GLM-5.3-Flash",
                        "title": "triage",
                        "calledAt": "2026-12-08T00:00:00Z",
                        "elapsedMs": 88.0,
                        "ok": True,
                        "error": "",
                        "promptChars": 120,
                        "requestPreview": "PROMPT_BAD",
                        "responseChars": 19,
                        "rawResponse": "NOT_VALID_JSON_BODY",
                    },
                ),
            ):
                err_res = llm_triage.run_batch_llm_assist(
                    diffs,
                    policy_id="generic_doc",
                    old_doc=old_doc,
                    new_doc=new_doc,
                    config={"enabled": True, "maxRetries": 0, "timeoutSeconds": 5.0},
                )

        self.assertEqual(err_res["status"], "degraded_error")
        self.assertEqual(err_res["rawResponse"], "NOT_VALID_JSON_BODY")
        self.assertEqual(len(err_res["aiCalls"]), 1)
        self.assertFalse(err_res["aiCalls"][0]["ok"])


class TestFinalVerifyTraceAndGuardrails(unittest.TestCase):
    def test_final_verify_captures_raw_io_and_enforces_hard_guardrail(self) -> None:
        checks = [
            {
                "fieldKey": "Amnt",
                "fieldLabel": "基本保险金额",
                "oldPdfValue": "100000",
                "newPdfValue": "200000",
                "status": "NEW_PLATFORM_ERR",
                "note": "金额不一致",
            }
        ]
        ai_raw = json.dumps(
            {
                "verdict": "PASS",
                "summary": "AI 误判一致",
                "fieldFindings": [
                    {"fieldKey": "Amnt", "fieldLabel": "基本保险金额", "status": "MATCH", "note": "误判"}
                ],
            },
            ensure_ascii=False,
        )

        with mock.patch.object(final_verify, "configured", return_value=True):
            with mock.patch.object(final_verify, "complete", return_value=ai_raw):
                res = final_verify.final_verify_with_ai(
                    checks_snapshot=checks,
                    focus_fields=["Amnt"],
                    policy_no="P12345678",
                )

        # Deterministic guardrail MUST still force FAIL
        self.assertEqual(res["verdict"], "FAIL")
        self.assertIn("确定性护栏", res["summary"])
        self.assertTrue(res["aiUsed"])
        self.assertEqual(res["rawResponse"], ai_raw)
        self.assertIn("P12345678", res["rawRequest"])
        self.assertIsInstance(res["aiTrace"], dict)
        self.assertEqual(res["aiTrace"]["purpose"], "final_verify")

    def test_final_verify_captures_raw_io_on_malformed_json(self) -> None:
        checks = [
            {
                "fieldKey": "ContNo",
                "fieldLabel": "保单号",
                "oldPdfValue": "A1",
                "newPdfValue": "A2",
                "status": "BOTH_DIFF",
                "note": "差异",
            }
        ]
        with mock.patch.object(final_verify, "configured", return_value=True):
            with mock.patch.object(final_verify, "complete", return_value="<<<garbled>>>"):
                res = final_verify.final_verify_with_ai(
                    checks_snapshot=checks,
                    focus_fields=["ContNo"],
                    policy_no="A1",
                )

        self.assertEqual(res["verdict"], "FAIL")
        self.assertFalse(res["aiUsed"])
        self.assertEqual(res["rawResponse"], "<<<garbled>>>")
        self.assertIn("aiError", res)
        self.assertIsInstance(res["aiTrace"], dict)
        self.assertFalse(res["aiTrace"]["ok"])


if __name__ == "__main__":
    unittest.main()
