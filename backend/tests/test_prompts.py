import json
from pathlib import Path

from app.prompts import render, scene_shell
from app.services import final_verify, model_scene


_REPO = Path(__file__).resolve().parents[2]


def _norm(text: str) -> str:
    return text.replace("\r\n", "\n").strip()


def test_scene_shells_are_the_text_published_in_the_guide():
    doc = _norm((_REPO / "docs" / "ai-base-scene-prompts.md").read_text(encoding="utf-8"))
    for name in ("recognize", "audit"):
        shell = _norm(scene_shell(name))
        assert shell in doc
        assert "={pageImage" not in shell
    assert "{pageImage}" not in scene_shell("audit")
    recognize = scene_shell("recognize").splitlines()
    assert recognize[-1] == "{pageImage}"
    assert not (_REPO / "backend" / "app" / "prompts" / "scenes" / "one_click.txt").exists()
    assert not (_REPO / "backend" / "app" / "prompts" / "tasks" / "one_click.txt").exists()


def test_task_prompts_render_without_leftover_slots():
    recognize = render(
        "recognize",
        page_number="5",
        section_line="参考章节分类：保险单明细",
        hint_block="该页PDF矢量文本极少或为空。",
    )
    assert recognize.title == "识别保险合同第 5 页"
    assert "第 5 页" in recognize.body
    assert "<<" not in recognize.body
    assert "data:image" not in recognize.body

    audit = render("page_audit", page_number="5", payload='{"pageNumber": 5}')
    assert audit.title == "第 5 页语义核对"
    assert "语义核对" in audit.body
    assert "不做 XML 三方核对" in audit.body

    final = render("final_verify", policy_no="P1", payload="{}")
    assert final.title == "保单 P1 核心字段终验"
    assert "PASS" in final.body and "FAIL" in final.body


def test_prompt_params_use_short_title_for_recognize(monkeypatch):
    monkeypatch.setenv("MODEL_IMAGE_PARAM", "pageImage")
    monkeypatch.delenv("MODEL_CONTENT_LENGTH", raising=False)
    params = model_scene.prompt_params(
        "",
        [
            {"type": "text", "text": "任务正文"},
            {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,QUJD"}},
        ],
        task="recognize",
        title="识别保险合同第 5 页",
    )
    by_key = {item["key"]: item["value"] for item in params}
    assert by_key["title"] == "识别保险合同第 5 页"
    assert by_key["pageImage"].startswith("data:image/")
    assert "pageImage2" not in by_key
    assert by_key["articleRefineContentLength"] == "8000"
    assert "data:image" not in by_key["articleContent"]


def test_audit_prompt_omits_blank_xml(monkeypatch):
    from app.services import vision

    monkeypatch.setenv("MODEL_BASE_URL", "http://10.0.131.90/api/domain/call/")
    monkeypatch.setenv("MODEL_TOKEN_URL", "http://10.0.131.90/api/getToken")
    monkeypatch.setenv("MODEL_DOMAIN", "scene-audit")
    monkeypatch.setenv("MODEL_VERSION", "1.0")
    monkeypatch.setenv("MODEL_APP_ID", "print-platform")
    monkeypatch.setenv("MODEL_CLIENT_KEY", "client-key")
    monkeypatch.setenv("MODEL_CLIENT_SEC", "client-secret")
    monkeypatch.delenv("MODEL_DISABLE_BUILTIN", raising=False)
    model_scene.clear_token_cache()
    seen: dict = {}

    def fake_urlopen(request, timeout=0):
        if request.full_url.endswith("/getToken"):
            return _Body({"data": {"token": "platform-token"}})
        body = json.loads(request.data.decode())
        seen["body"] = body
        return _Body(
            {
                "code": 1,
                "data": {
                    "content": json.dumps(
                        {"pageNumber": 5, "verdict": "CONSISTENT", "summary": "一致"},
                        ensure_ascii=False,
                    )
                },
            }
        )

    monkeypatch.setattr(model_scene.urllib.request, "urlopen", fake_urlopen)
    result = vision.audit_page(
        5,
        {"fullText": "保额 100"},
        {"fullText": "保额 100"},
        {"contNo": "", "amnt": "  "},
    )
    content = next(item["value"] for item in seen["body"]["promptParams"] if item["key"] == "articleContent")
    title = next(item["value"] for item in seen["body"]["promptParams"] if item["key"] == "title")
    assert title == "第 5 页语义核对"
    assert '"xmlSummary"' not in content
    assert "你是中国保险" not in title
    assert result["verdict"] == "CONSISTENT"


def test_audit_rejects_response_without_verdict(monkeypatch):
    from app.services.vision import VisionServiceError, audit_page

    monkeypatch.setenv("MODEL_BASE_URL", "http://10.0.131.90/api/domain/call/")
    monkeypatch.setenv("MODEL_TOKEN_URL", "http://10.0.131.90/api/getToken")
    monkeypatch.setenv("MODEL_DOMAIN", "scene-audit")
    monkeypatch.setenv("MODEL_VERSION", "1.0")
    monkeypatch.setenv("MODEL_APP_ID", "print-platform")
    monkeypatch.setenv("MODEL_CLIENT_KEY", "client-key")
    monkeypatch.setenv("MODEL_CLIENT_SEC", "client-secret")
    monkeypatch.delenv("MODEL_DISABLE_BUILTIN", raising=False)
    model_scene.clear_token_cache()

    def fake_urlopen(request, timeout=0):
        if request.full_url.endswith("/getToken"):
            return _Body({"data": {"token": "platform-token"}})
        return _Body({"code": 1, "data": {"content": '{"summary":"看不懂"}'}})

    monkeypatch.setattr(model_scene.urllib.request, "urlopen", fake_urlopen)
    try:
        audit_page(3, {"fullText": "甲"}, {"fullText": "乙"}, None)
    except VisionServiceError as exc:
        assert exc.status_code == 502
        assert "有效核对结论" in str(exc)
    else:
        raise AssertionError("expected VisionServiceError")


def test_final_verify_falls_back_when_model_output_is_unusable(monkeypatch):
    monkeypatch.setattr(final_verify, "configured", lambda: True)
    checks = [
        {
            "fieldKey": "Amnt",
            "fieldLabel": "保额",
            "status": "NEW_PLATFORM_ERR",
            "oldPdfValue": "1",
            "newPdfValue": "2",
            "exempted": False,
        }
    ]

    monkeypatch.setattr(final_verify, "complete", lambda *_args, **_kwargs: "不是 JSON")
    broken = final_verify.final_verify_with_ai(checks_snapshot=checks, focus_fields=["Amnt"], policy_no="P1")
    assert broken["aiUsed"] is False
    assert broken["verifyEngine"] == "rule_fallback"
    assert "降级规则终验" in broken["summary"]

    monkeypatch.setattr(final_verify, "complete", lambda *_args, **_kwargs: '{"verdict":"MAYBE"}')
    unknown = final_verify.final_verify_with_ai(checks_snapshot=checks, focus_fields=["Amnt"], policy_no="P1")
    assert unknown["aiUsed"] is False
    assert "未返回有效结论" in unknown["summary"]


class _Body:
    def __init__(self, payload: dict):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self):
        return json.dumps(self.payload).encode()
