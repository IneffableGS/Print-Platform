from __future__ import annotations

import importlib.util
import sys
import types
import unittest
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

# Allow running pure-Python semantic tests even when optional rapidfuzz wheel is absent
try:
    import rapidfuzz  # noqa: F401
except ImportError:
    import difflib

    rf_mod = types.ModuleType("rapidfuzz")
    rf_dist = types.ModuleType("rapidfuzz.distance")
    rf_fuzz = types.ModuleType("rapidfuzz.fuzz")

    class _LevenshteinShim:
        @staticmethod
        def normalized_similarity(a: str, b: str) -> float:
            return difflib.SequenceMatcher(None, a, b).ratio()

        @staticmethod
        def normalized_distance(a: str, b: str) -> float:
            return 1.0 - difflib.SequenceMatcher(None, a, b).ratio()

    rf_dist.Levenshtein = _LevenshteinShim
    rf_fuzz.ratio = lambda a, b: difflib.SequenceMatcher(None, a, b).ratio() * 100.0
    rf_mod.distance = rf_dist
    rf_mod.fuzz = rf_fuzz
    sys.modules["rapidfuzz"] = rf_mod
    sys.modules["rapidfuzz.distance"] = rf_dist
    sys.modules["rapidfuzz.fuzz"] = rf_fuzz


def _load_pdf_compare_submodule(name: str):
    pkg_name = "app.services.pdf_compare"
    if pkg_name not in sys.modules:
        for parent in ("app", "app.services", pkg_name):
            if parent not in sys.modules:
                pkg = types.ModuleType(parent)
                pkg.__path__ = [str(BACKEND_DIR / parent.replace(".", "/"))]
                sys.modules[parent] = pkg
    full_name = f"{pkg_name}.{name}"
    if full_name in sys.modules:
        return sys.modules[full_name]
    mod_path = BACKEND_DIR / "app" / "services" / "pdf_compare" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(full_name, mod_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[full_name] = mod
    spec.loader.exec_module(mod)
    return mod


_normalize = _load_pdf_compare_submodule("normalize")
_text_diff = _load_pdf_compare_submodule("text_diff")
_semantic = _load_pdf_compare_submodule("semantic")

are_semantically_equivalent_text = _normalize.are_semantically_equivalent_text
canonicalize_semantic_string = _normalize.canonicalize_semantic_string
critical_tokens = _normalize.critical_tokens
is_margin_sidebar_text = _normalize.is_margin_sidebar_text
is_page_footer = _normalize.is_page_footer
normalize_checkbox_semantics = _normalize.normalize_checkbox_semantics
strip_invisible_nonchars = _normalize.strip_invisible_nonchars
tokens_differ = _normalize.tokens_differ
refine_semantic_diffs = _semantic.refine_semantic_diffs
_classify_with_evidence = _text_diff._classify_with_evidence


class SemanticDiffAccuracyTests(unittest.TestCase):
    def test_strip_invisible_nonchars_removes_u_ffff_padding(self) -> None:
        raw = "被保险人：\uffff\uffff\uffff陈小八\u200b\ufeff"
        self.assertEqual(strip_invisible_nonchars(raw), "被保险人：陈小八")
        eq, reason = are_semantically_equivalent_text(raw, "被保险人：陈小八")
        self.assertTrue(eq)
        self.assertTrue(reason)

    def test_margin_sidebar_detected_as_chrome(self) -> None:
        for txt in ("01/02 保险单", "电子投保单 08/22", "现金价值表01/02", "01/09客户服务指南", "批注栏 01/01"):
            self.assertTrue(is_margin_sidebar_text(txt), f"Expected sidebar: {txt}")
            self.assertTrue(is_page_footer(txt), f"Expected page footer/chrome: {txt}")
        self.assertFalse(is_margin_sidebar_text("保险合同编号：8808128327101488"))

    def test_checkbox_currency_date_semantic_equivalence(self) -> None:
        # Wingdings2 'R' vs Unicode '✓' and '□' vs vector box
        self.assertEqual(
            normalize_checkbox_semantics("证件类型：R身份证 □其他"),
            normalize_checkbox_semantics("证件类型：✓身份证 其他"),
        )
        eq, _ = are_semantically_equivalent_text(
            "（大写） 壹万元整 （小写）￥ 10000.00元",
            "（大写）壹万元整 （小写）¥10,000.00",
        )
        self.assertTrue(eq)
        self.assertEqual(canonicalize_semantic_string("￥ 10000.00元"), "¥10000.00")

        eq_date, _ = are_semantically_equivalent_text(
            "证件有效期限：至2028年11月21日",
            "证件有效期限：2028-11-21",
        )
        self.assertTrue(eq_date)
        self.assertFalse(tokens_differ("10,000.00", "10000.00"))
        self.assertFalse(tokens_differ("2028年11月21日", "2028-11-21"))
        self.assertEqual(critical_tokens("￥10,000.00 2028年11月21日")["amounts"], ["10000.00"])
        self.assertEqual(critical_tokens("￥10,000.00 2028年11月21日")["dates"], ["2028-11-21"])

    def test_genuine_semantic_differences_classified_accurately(self) -> None:
        # Missing checkbox checkmark must be HIGH business_content
        diff_type, risk, ev = _classify_with_evidence(
            "交费方式：R银行自动转账 □柜面代收 □其他",
            "交费方式：银行自动转账 柜面代收 其他",
        )
        self.assertEqual(diff_type, "business_content")
        self.assertEqual(risk, "high")
        self.assertEqual(ev.get("riskReason"), "checkbox_selection_change")

        # Test address placeholder leak must be HIGH numeric/business_content
        diff_type_addr, risk_addr, _ = _classify_with_evidence(
            "保险公司地址（合同签发地）及邮编：北京市西城区宣武门外大街6号 100052",
            "保险公司地址（合同签发地）及邮编：北京市市辖区东城区测试签发地落到合同上 100000",
        )
        self.assertEqual(risk_addr, "high")
        self.assertIn(diff_type_addr, ("numeric", "business_content"))

        # Date change must ALWAYS stay HIGH numeric and never downgrade as list_prefix_only
        diff_type_date, risk_date, ev_date = _classify_with_evidence(
            "Effective 2026-09-18",
            "Effective 2026-10-01",
        )
        self.assertEqual(diff_type_date, "numeric")
        self.assertEqual(risk_date, "high")
        self.assertEqual(ev_date.get("riskReason"), "numeric_token_change")

        # Pure list numbering prefix ("1." on 特别约定) must be LOW informational
        diff_type_list, risk_list, ev_list = _classify_with_evidence(
            "1.瑞众福临门（少儿3.0版）年金保险（分红型）:本险种含人生保障年金责任。",
            "瑞众福临门（少儿3.0版）年金保险（分红型）:本险种含人生保障年金责任。",
        )
        self.assertEqual(diff_type_list, "text")
        self.assertEqual(risk_list, "low")
        self.assertTrue(ev_list.get("informational"))

    def test_refine_semantic_diffs_handles_equivalence_sidebars_and_relocated_fields(self) -> None:
        old_pages = [
            {"pageNumber": 5, "rawText": "保险合同编号：8808128327101488\n交费频率：年交\n生存保险金受益人：陈小八"},
            {"pageNumber": 6, "rawText": "销售人员姓名及执业证编码：赵* 02001411000080002018016367"},
        ]
        new_pages = [
            {"pageNumber": 5, "rawText": "保险合同编号：8808128327101488"},
            {"pageNumber": 6, "rawText": "险种名称 瑞众福临门\n交费频率：年交\n生存保险金受益人\n别的字段\n陈小八"},
        ]
        raw_diffs = [
            # 1. Pure semantic equivalent -> dropped
            {
                "id": "d-eq",
                "diffType": "text",
                "risk": "medium",
                "oldPage": 5,
                "newPage": 5,
                "oldText": "币值单位：人民币（元）",
                "newText": "币值单位：人民币(元)",
                "evidence": {"op": "replace"},
            },
            # 2. Margin sidebar chrome -> downgraded to low layout informational
            {
                "id": "d-margin",
                "diffType": "text",
                "risk": "medium",
                "oldPage": 5,
                "newPage": 5,
                "oldText": "01/02 保险单",
                "newText": "保险单 01/02",
                "evidence": {"op": "replace"},
            },
            # 3. Relocated field (交费频率：年交 moved P5 -> P6) -> downgraded to layout/low informational
            {
                "id": "d-reloc",
                "diffType": "business_content",
                "risk": "high",
                "needsReview": True,
                "oldPage": 5,
                "newPage": 5,
                "oldText": "交费频率：年交",
                "newText": "",
                "evidence": {"op": "delete"},
            },
            # 4. Truly missing field (生存保险金受益人) -> preserved as HIGH
            {
                "id": "d-missing",
                "diffType": "business_content",
                "risk": "high",
                "needsReview": True,
                "oldPage": 5,
                "newPage": 5,
                "oldText": "生存保险金受益人：陈小八",
                "newText": "",
                "evidence": {"op": "delete"},
            },
        ]
        refined = refine_semantic_diffs(raw_diffs, old_pages, new_pages)
        by_id = {d["id"]: d for d in refined}

        self.assertNotIn("d-eq", by_id)
        self.assertEqual(by_id["d-margin"]["risk"], "low")
        self.assertEqual(by_id["d-margin"]["diffType"], "layout")
        self.assertEqual(by_id["d-reloc"]["risk"], "low")
        self.assertEqual(by_id["d-reloc"]["diffType"], "layout")
        self.assertEqual(by_id["d-reloc"]["evidence"].get("riskReason"), "relocated_field_same_value")
        self.assertTrue(by_id["d-reloc"]["evidence"].get("informational"))
        self.assertEqual(by_id["d-missing"]["risk"], "high")
        self.assertEqual(by_id["d-missing"]["diffType"], "business_content")


if __name__ == "__main__":
    unittest.main()
