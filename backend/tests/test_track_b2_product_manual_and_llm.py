"""Track B2 tests: ProductManualPolicy, Decision 4 risk matrix, and Decision 3 Default-On Batch LLM."""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import pymupdf
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.services.batch_verify import build_verification_payload_from_files
from app.services.doc_policies import ProductManualPolicy, get_policy, resolve_policy
from app.services.pdf_compare.engine import compare_pdf_bytes
from app.services.pdf_compare.llm_triage import DEFAULT_LLM_ASSIST_CONFIG

_FONT_CANDIDATES = (
    Path("C:/Windows/Fonts/msyh.ttc"),
    Path("C:/Windows/Fonts/simsun.ttc"),
    Path("C:/Windows/Fonts/simhei.ttf"),
)


def _cjk_font() -> str:
    for cand in _FONT_CANDIDATES:
        if cand.is_file():
            return str(cand)
    raise RuntimeError("No CJK font found")


def _build_manual_pdf(lines: list[str], *, table_rows: list[list[str]] | None = None) -> bytes:
    font_path = _cjk_font()
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_font(fontname="song", fontfile=font_path)
    y = 70.0
    for line in lines:
        page.insert_text(pymupdf.Point(56, y), line, fontname="song", fontsize=11)
        y += 22.0
    if table_rows:
        y += 12.0
        for r_idx, row in enumerate(table_rows):
            ry0 = y + r_idx * 26.0
            ry1 = ry0 + 26.0
            for c_idx, cell in enumerate(row):
                rx0 = 56.0 + c_idx * 140.0
                rx1 = rx0 + 140.0
                page.draw_rect(pymupdf.Rect(rx0, ry0, rx1, ry1), color=(0, 0, 0), width=0.8)
                page.insert_text(pymupdf.Point(rx0 + 6, ry0 + 17), cell, fontname="song", fontsize=10)
    data = doc.tobytes()
    doc.close()
    return data


class _FakeLlmClient:
    def __init__(self, *, available: bool = True, fail_exc: Exception | None = None, payload: dict[str, Any] | None = None):
        self.model_name = "Fake-Batch-GLM"
        self.model_version = "2.0"
        self._available = available
        self._fail_exc = fail_exc
        self._payload = payload or {}

    def is_available(self) -> bool:
        return self._available

    def run_json_task(self, *, title: str, prompt_body: str, timeout_seconds: float) -> dict[str, Any]:
        del title, prompt_body, timeout_seconds
        if self._fail_exc is not None:
            raise self._fail_exc
        return copy.deepcopy(self._payload)


def test_b2_product_manual_detection_identity_and_decision4_risk_matrix() -> None:
    assert isinstance(get_policy("product_manual"), ProductManualPolicy)
    old_lines = [
        "111107-产品说明书",
        "瑞众人寿保险有限责任公司《瑞众传家宝（瑞众一号版）终身寿险》产品说明书",
        "风险提示：本产品说明书仅供参考。",
        "投保条件：投保年龄0至70周岁，犹豫期15天。",
        "保险责任：身故保险金按基本保险金额给付。",
        "责任免除：因投保人对被保险人的故意杀害导致身故不承担给付责任。",
        "利益演示举例：",
        "被保险人：华先生，30周岁",
        "第1页,共2页",
    ]
    # Case 1: Only fictional demo persona name + footer changed -> both downgraded low/informational -> REVIEW_REQUIRED (not FAIL)
    new_persona_only = list(old_lines)
    new_persona_only[7] = "被保险人：陈先生，30周岁"
    new_persona_only = new_persona_only[:-1]

    old_pdf = _build_manual_pdf(old_lines)
    new_pdf_persona = _build_manual_pdf(new_persona_only)
    res_persona = compare_pdf_bytes(
        old_pdf,
        new_pdf_persona,
        task_id="PC-B2-PERSONA",
        old_name="111107-产品说明书.pdf",
        new_name="111107-产品说明书-v2.pdf",
        include_core_checks=True,
    )
    assert res_persona["documentType"] == "product_manual"
    assert res_persona["documentIdentity"]["issuerCode"] == "RZ"
    assert res_persona["documentIdentity"]["productCode"] == "111107"
    persona_diffs = [
        d for d in res_persona["diffs"]
        if d["diffType"] in {"text", "business_content", "numeric"}
    ]
    assert persona_diffs
    assert all(d["risk"] == "low" for d in persona_diffs)
    assert any((d.get("evidence") or {}).get("policyCategory") == "demo_persona_name" for d in persona_diffs)
    assert any((d.get("evidence") or {}).get("originalRisk") in {"high", "medium"} for d in persona_diffs)
    assert res_persona["verdict"] != "存在异常"

    # Case 2: Demo persona name + benefit amount / exclusion / insurer entity changed -> MUST stay high & FAIL
    new_substantive = list(old_lines)
    new_substantive[7] = "被保险人：陈先生，35周岁"
    new_substantive[4] = "保险责任：身故保险金按基本保险金额120%给付。"
    new_pdf_substantive = _build_manual_pdf(new_substantive)
    res_sub = compare_pdf_bytes(
        old_pdf,
        new_pdf_substantive,
        task_id="PC-B2-HIGH",
        old_name="111107-产品说明书.pdf",
        new_name="111107-产品说明书-v2.pdf",
        include_core_checks=True,
    )
    assert res_sub["verdict"] == "存在异常"
    high_diffs = [d for d in res_sub["diffs"] if d["risk"] == "high"]
    assert len(high_diffs) >= 2

    # Case 3: Gender assumption change ("男" -> "女") in demo line MUST NOT downgrade
    gender_old = list(old_lines)
    gender_old[7] = "被保险人：华先生，男，30周岁"
    gender_new = list(old_lines)
    gender_new[7] = "被保险人：华先生，女，30周岁"
    res_gender = compare_pdf_bytes(
        _build_manual_pdf(gender_old),
        _build_manual_pdf(gender_new),
        task_id="PC-B2-GENDER",
        old_name="111107-产品说明书.pdf",
        new_name="111107-产品说明书-v2.pdf",
        include_core_checks=False,
    )
    assert res_gender["verdict"] == "存在异常"
    assert any(
        d["risk"] == "high" and "男" in str(d.get("oldText") or "") and "女" in str(d.get("newText") or "")
        for d in res_gender["diffs"]
    )


def test_b2_batch_llm_default_on_kill_switches_guardrails_and_degradation(tmp_path: Path) -> None:
    old_lines = [
        "111107-产品说明书",
        "华夏人寿保险股份有限公司《华夏传家宝（瑞众一号版）终身寿险》产品说明书",
        "风险提示与犹豫期说明：投保人享有15日犹豫期，利益演示如下。",
    ]
    new_lines = [
        "111107-产品说明书",
        "瑞众人寿保险有限责任公司《瑞众传家宝（瑞众一号版）终身寿险》产品说明书",
        "风险提示与犹豫期说明：投保人享有15日犹豫期，利益演示如下。",
    ]
    old_pdf = _build_manual_pdf(old_lines)
    new_pdf = _build_manual_pdf(new_lines)

    # 1) Role isolation: LLM tries to dismiss a deterministic high-risk diff AND emits an ungrounded hallucinated quote
    fake_client = _FakeLlmClient(
        available=True,
        payload={
            "summary": "公司主体及险种名称随品牌切换同步更名。",
            "clusters": [
                {
                    "clusterId": "C1",
                    "theme": "品牌更名同源变更",
                    "diffIds": ["DIFF-0001"],
                    "explanation": "华夏人寿变更为瑞众人寿",
                }
            ],
            "diffNotes": {"DIFF-0001": "公司名称及条款标题同源更新"},
            "dismissDiffIds": ["DIFF-0001"],
            "suggestions": [
                {
                    "claim": "发现瑞众人寿标题引用",
                    "quote": "瑞众人寿保险有限责任公司",
                    "side": "new",
                    "suggestedRisk": "high",
                },
                {
                    "claim": "模型编造的虚假金额变化",
                    "quote": "不存在的编造条款99999元",
                    "side": "new",
                    "suggestedRisk": "high",
                },
            ],
        },
    )
    res_llm = compare_pdf_bytes(
        old_pdf,
        new_pdf,
        task_id="PC-B2-LLM1",
        old_name="old.pdf",
        new_name="new.pdf",
        include_core_checks=True,
        llm_assist_config=DEFAULT_LLM_ASSIST_CONFIG,
        llm_client=fake_client,
    )
    # Deterministic diff MUST NOT be deleted or downgraded
    assert res_llm["verdict"] == "存在异常"
    assert res_llm["summary"]["highRiskCount"] >= 1
    assert any(d["id"] == "DIFF-0001" and d["risk"] == "high" for d in res_llm["diffs"])
    assist = res_llm["llmAssist"]
    assert assist["status"] == "completed"
    assert assist["clusters"][0]["diffIds"] == ["DIFF-0001"]
    assert assist["conflicts"][0]["diffId"] == "DIFF-0001"
    assert assist["conflicts"][0]["resolution"] == "deterministic_authoritative"
    assert len(assist["suggestions"]) == 2
    assert all(s["status"] == "LLM_SUGGESTION" and s["authoritative"] is False for s in assist["suggestions"])
    assert assist["suggestions"][0]["quoteVerified"] is True
    assert assist["suggestions"][1]["quoteVerified"] is False
    # Unverified suggestions NEVER enter official diffs list
    assert not any("99999" in str(d.get("newText") or "") for d in res_llm["diffs"])

    # 2) Timeout / error degradation leaves deterministic results completely intact
    timeout_client = _FakeLlmClient(available=True, fail_exc=TimeoutError("simulated timeout"))
    res_timeout = compare_pdf_bytes(
        old_pdf,
        new_pdf,
        task_id="PC-B2-TO",
        old_name="old.pdf",
        new_name="new.pdf",
        llm_assist_config=DEFAULT_LLM_ASSIST_CONFIG,
        llm_client=timeout_client,
    )
    assert res_timeout["verdict"] == res_llm["verdict"]
    assert len(res_timeout["diffs"]) == len(res_llm["diffs"])
    assert res_timeout["llmAssist"]["status"] == "degraded_timeout"

    # 3) Per-task disable switch + System Settings default-on + kill switch via API
    db_path = tmp_path / "b2_settings.db"
    settings = Settings(
        database_url=f"sqlite+pysqlite:///{db_path.as_posix()}",
        evidence_dir=str(tmp_path / "evidence"),
        pdf_compare_dir=str(tmp_path / "pdf-compare"),
        batch_tmp_dir=str(tmp_path / "batch-tmp"),
    )
    app = create_app(settings)
    with TestClient(app) as client:
        s_get = client.get("/api/v1/workbench-settings").json()["data"]["settings"]
        assert s_get["llmAssist"]["enabled"] is True

        # Task runs with Default-On (gracefully degraded_unconfigured if model_scene env is absent)
        r_on = client.post(
            "/api/v1/pdf-compare/tasks",
            files={
                "old_pdf": ("old.pdf", old_pdf, "application/pdf"),
                "new_pdf": ("new.pdf", new_pdf, "application/pdf"),
            },
        ).json()["data"]["task"]
        assert r_on["llmAssist"]["enabled"] is True
        assert r_on["llmAssist"]["status"] in {"degraded_unconfigured", "completed"}
        assert r_on["verdict"] == "存在异常"

        # Task-level override off
        r_off = client.post(
            "/api/v1/pdf-compare/tasks",
            data={"llmEnabled": "false"},
            files={
                "old_pdf": ("old.pdf", old_pdf, "application/pdf"),
                "new_pdf": ("new.pdf", new_pdf, "application/pdf"),
            },
        ).json()["data"]["task"]
        assert r_off["llmAssist"]["status"] == "disabled_by_task"
        assert r_off["verdict"] == "存在异常"

        # System setting kill switch off
        s_put = client.put(
            "/api/v1/workbench-settings",
            json={"llmAssist": {"enabled": False}},
        ).json()["data"]["settings"]
        assert s_put["llmAssist"]["enabled"] is False
        r_sys_off = client.post(
            "/api/v1/pdf-compare/tasks",
            files={
                "old_pdf": ("old.pdf", old_pdf, "application/pdf"),
                "new_pdf": ("new.pdf", new_pdf, "application/pdf"),
            },
        ).json()["data"]["task"]
        assert r_sys_off["llmAssist"]["status"] == "disabled_by_setting"

    # 4) Batch verify helper integration
    old_f = tmp_path / "old_b.pdf"
    new_f = tmp_path / "new_b.pdf"
    old_f.write_bytes(old_pdf)
    new_f.write_bytes(new_pdf)
    batch_payload = build_verification_payload_from_files(
        policy_no="MANUAL-001",
        old_pdf_path=old_f,
        new_pdf_path=new_f,
        batch_item_id="BI-B2-1",
        llm_client=fake_client,
    )
    assert batch_payload["verdict"] == "FAIL"
    assert batch_payload["documentType"] == "product_manual"
    assert batch_payload["llmAssist"]["status"] == "completed"
