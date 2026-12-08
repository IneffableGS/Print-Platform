"""ProductManualPolicy: domain rules, structured checks, and Decision 4 risk matrix for product manuals."""

from __future__ import annotations

import copy
import re
from pathlib import Path
from typing import Any

from app.services.doc_policies.base import (
    BaseDocumentPolicy,
    DocumentIdentity,
    PolicyDiffContext,
)
from app.services.pdf_compare.normalize import (
    INSURER_ENTITY_RE,
    extract_changed_spans,
    is_page_footer,
    normalize_text,
)

_MANUAL_STRONG_KWS = ("产品说明书", "利益演示", "现金价值", "风险提示", "犹豫期")
_MANUAL_MEDIUM_KWS = ("保险责任", "责任免除", "投保举例", "演示假设", "保单年度", "累计已交保费")
_CONTRACT_ONLY_KWS = ("保险合同编号", "投保单印刷号", "投保人姓名：", "被保险人姓名：", "身故受益人：")

_PRODUCT_CODE_RE = re.compile(r"(?:产品编号|险种代码|备案编号|^|[^A-Za-z0-9])(\d{5,8})(?:[-_—]|$|[^0-9])")
_TITLE_BOOK_RE = re.compile(r"《([^》]{3,80})》")
_VERSION_RE = re.compile(
    r"(?:（([^）]{1,24}版)）|\(([^)]{1,24}版)\)|[Vv]\s*\d+(?:\.\d+)+|第\s*[0-9一二三四五六七八九十]+\s*版)"
)
_EFFECTIVE_DATE_RE = re.compile(
    r"(?:自|生效日期[：:\s]*|实施日期[：:\s]*|备案日期[：:\s]*)(\d{4}[-年/]\d{1,2}[-月/]\d{1,2}日?)"
)

_PERSONA_CONTEXT_RE = re.compile(r"(?:被保险人|投保人|示例|举例|演示|利益演示)")
_PERSONA_HONORIFIC_NAME_RE = re.compile(r"[\u4e00-\u9fff]{1,2}(?:先生|女士|小姐)")
_PERSONA_NAME_RE = re.compile(
    r"(?:[\u4e00-\u9fff]{1,2}(?:先生|女士|小姐)|[\u4e00-\u9fff]{2,4})"
)
_ENTITY_HINT_RE = re.compile(r"(?:保险|公司|集团|股份|有限|责任)")
_NON_PERSONA_STOPWORDS = re.compile(
    r"(?:公司|股份|有限|责任|条款|说明书|合同|保费|保额|周岁|年龄|年度|比例|责任|免除|犹豫|给付|身故|全残|养老|终身|寿险|男|女|岁|年|元|万|期|率)"
)
_DELIM_RE = re.compile(r"[：:，,。、；;（）()\s]")
_EXCLUSION_RE = re.compile(r"(?:责任免除|除外责任|不承担给付|免责|不予赔付|不在保障范围)")
_COVERAGE_RE = re.compile(r"(?:保险责任|保障范围|给付责任|身故保险金|全残保险金|满期保险金)")
_ASSUMPTION_RE = re.compile(
    r"(?:投保条件|投保年龄|交费期间|保险期间|犹豫期|等待期|演示假设|演示利率|假设|保底利率|结算利率)"
)
_PAYOUT_RE = re.compile(
    r"(?:给付比例|计算公式|给付系数|基本保额|已交保费|现金价值|利益演示|\d+(?:\.\d+)?%)"
)
_REGULATORY_RE = re.compile(
    r"(?:生效日期|备案号|备案编号|银保监|金监|免责声明|仅供参考|以条款为准|有效保险合同为准)"
)


def _doc_text_pages(doc: dict[str, Any]) -> list[tuple[int, str]]:
    return [
        (int(p["pageNumber"]), str(p.get("lineText") or p.get("rawText") or ""))
        for p in (doc.get("pages") or [])
    ]


def _sample_text(doc: dict[str, Any], max_pages: int = 5) -> str:
    return "\n".join(txt for _pno, txt in _doc_text_pages(doc)[:max_pages] if txt)


_CLAUSE_BOOK_RE = re.compile(r"《([^》]{2,80}条款[^》]{0,20})》")


def _find_snippet(
    pages: list[tuple[int, str]],
    pattern: re.Pattern[str],
    *,
    capture_line: bool = False,
) -> tuple[str, int]:
    for pno, text in pages:
        for line in text.splitlines():
            m = pattern.search(line)
            if m:
                if capture_line:
                    snippet = normalize_text(line)
                else:
                    raw = next((g for g in m.groups() if g), m.group(0))
                    snippet = (raw or "").strip()
                if snippet:
                    return snippet[:160], pno
    return "", 1


def _issuer_code_from_text(text: str) -> str:
    m = INSURER_ENTITY_RE.search(text or "")
    if not m:
        return "INSURER"
    ent = m.group(0)
    if "瑞众" in ent:
        return "RZ"
    if "华夏" in ent:
        return "HX"
    return normalize_text(ent)[:8].upper() or "INSURER"


def _spans_overlap_pattern(
    text: str,
    span: Any,
    pattern: re.Pattern[str],
) -> bool:
    if not text or not isinstance(span, (list, tuple)) or len(span) != 2:
        return False
    s0, s1 = int(span[0]), int(span[1])
    for m in pattern.finditer(text):
        if m.start() < s1 and s0 < m.end():
            return True
    return False


def _expand_persona_token(text: str, span: Any, fallback: str) -> str:
    if not text or not isinstance(span, (list, tuple)) or len(span) != 2:
        return normalize_text(fallback)
    start, end = int(span[0]), int(span[1])
    if start < 0 or end > len(text) or start > end:
        return normalize_text(fallback)
    left = start
    while left > 0 and not _DELIM_RE.match(text[left - 1]):
        left -= 1
    right = end
    while right < len(text) and not _DELIM_RE.match(text[right]):
        right += 1
    token = normalize_text(text[left:right])
    if token:
        return token
    return normalize_text(fallback)


def _looks_pure_demo_persona_change(
    old_text: str,
    new_text: str,
    changed_spans: list[dict[str, Any]],
) -> bool:
    if not changed_spans:
        return False
    old_norm = normalize_text(old_text)
    new_norm = normalize_text(new_text)
    combined_ctx = f"{old_norm} {new_norm}"
    has_slot_ctx = bool(re.search(r"(?:被保险人|投保人|示例)[：:]", combined_ctx))
    # Never downgrade if insurer entity or formal clause title is modified
    for s in changed_spans:
        if (
            _spans_overlap_pattern(old_norm, s.get("oldSpan"), INSURER_ENTITY_RE)
            or _spans_overlap_pattern(new_norm, s.get("newSpan"), INSURER_ENTITY_RE)
            or _spans_overlap_pattern(old_norm, s.get("oldSpan"), _TITLE_BOOK_RE)
            or _spans_overlap_pattern(new_norm, s.get("newSpan"), _TITLE_BOOK_RE)
        ):
            return False

    matched_honorific_pair = False
    for s in changed_spans:
        raw_o = normalize_text(str(s.get("old") or ""))
        raw_n = normalize_text(str(s.get("new") or ""))
        if not raw_o and not raw_n:
            continue
        o_seg = _expand_persona_token(old_norm, s.get("oldSpan"), raw_o)
        n_seg = _expand_persona_token(new_norm, s.get("newSpan"), raw_n)
        if any(ch.isdigit() for ch in o_seg + n_seg + raw_o + raw_n):
            return False
        if _NON_PERSONA_STOPWORDS.search(raw_o + raw_n) or _NON_PERSONA_STOPWORDS.search(o_seg + n_seg):
            return False
        if _ENTITY_HINT_RE.search(o_seg + n_seg):
            return False
        if len(o_seg) > 6 or len(n_seg) > 6:
            return False
        both_honorific = bool(
            _PERSONA_HONORIFIC_NAME_RE.fullmatch(o_seg)
            and _PERSONA_HONORIFIC_NAME_RE.fullmatch(n_seg)
        )
        if both_honorific:
            matched_honorific_pair = True
            continue
        if has_slot_ctx and _PERSONA_NAME_RE.fullmatch(o_seg) and _PERSONA_NAME_RE.fullmatch(n_seg):
            continue
        return False
    return bool(matched_honorific_pair or (_PERSONA_CONTEXT_RE.search(combined_ctx) and has_slot_ctx))


class ProductManualPolicy(BaseDocumentPolicy):
    """Strategy for insurance product manuals (产品说明书) enforcing Decision 4 risk rules."""

    policy_id = "product_manual"
    policy_version = "1.0.0"
    display_name = "保险产品说明书"
    prompt_namespace = "product_manual"
    alignment_mode_preference = "auto"

    def detect_confidence(
        self,
        old_doc: dict[str, Any],
        new_doc: dict[str, Any],
        old_name: str = "",
        new_name: str = "",
    ) -> float:
        sample = f"{old_name} {new_name}\n{_sample_text(old_doc)}\n{_sample_text(new_doc)}"
        if not sample.strip():
            return 0.0
        strong = sum(1 for kw in _MANUAL_STRONG_KWS if kw in sample)
        med = sum(1 for kw in _MANUAL_MEDIUM_KWS if kw in sample)
        contract_hits = sum(1 for kw in _CONTRACT_ONLY_KWS if kw in sample)
        title_hit = 1 if ("产品说明书" in sample or "说明书" in f"{old_name} {new_name}") else 0
        score = 0.25 * title_hit + 0.18 * strong + 0.08 * med - 0.30 * contract_hits
        return round(max(0.0, min(1.0, score)), 4)

    def extract_document_identity(
        self,
        old_doc: dict[str, Any],
        new_doc: dict[str, Any],
        old_name: str = "",
        new_name: str = "",
    ) -> DocumentIdentity:
        old_pages = _doc_text_pages(old_doc)
        new_pages = _doc_text_pages(new_doc)
        new_full = "\n".join(txt for _p, txt in new_pages)
        old_full = "\n".join(txt for _p, txt in old_pages)
        combined = f"{new_name}\n{new_full}\n{old_name}\n{old_full}"

        issuer_code = _issuer_code_from_text(new_full or old_full)
        code_m = _PRODUCT_CODE_RE.search(f"{new_name} {old_name} {new_full[:1200]}")
        product_code = code_m.group(1) if code_m else "PM"

        title_val, _ = _find_snippet(new_pages, _TITLE_BOOK_RE)
        if not title_val:
            title_val, _ = _find_snippet(old_pages, _TITLE_BOOK_RE)
        if not title_val:
            title_val = Path(new_name or old_name or "product_manual").stem

        ver_m = _VERSION_RE.search(f"{title_val} {new_name} {new_full[:1200]}")
        version_tag = (
            next((g for g in ver_m.groups() if g), ver_m.group(0))
            if ver_m
            else "V1"
        )
        eff_val, _ = _find_snippet(new_pages, _EFFECTIVE_DATE_RE)
        document_key = f"{issuer_code}:{product_code}:{normalize_text(version_tag) or 'V1'}"
        secondary = {
            k: v
            for k, v in (
                ("productName", title_val),
                ("effectiveDate", eff_val),
            )
            if v
        }
        return DocumentIdentity(
            document_type=self.policy_id,
            document_key=document_key,
            policy_no="",
            display_title=title_val,
            issuer_code=issuer_code,
            product_code=product_code,
            version_tag=version_tag,
            secondary_keys=secondary,
        )

    def extract_structured_checks(
        self,
        old_page_texts: list[tuple[int, str]],
        new_page_texts: list[tuple[int, str]],
        *,
        policy_no: str = "",
        allow_both_absent_match: bool = False,
        logical_tables: list[dict[str, Any]] | None = None,
    ) -> tuple[list[dict[str, Any]], dict[str, str]]:
        del policy_no
        specs: list[tuple[str, str, re.Pattern[str], bool]] = [
            ("InsurerName", "公司主体名称", INSURER_ENTITY_RE, False),
            ("ProductName", "产品说明书名称", _TITLE_BOOK_RE, False),
            ("ClauseReference", "对应条款名称", _CLAUSE_BOOK_RE, False),
            ("EligibilityCondition", "投保条件与计算假设", _ASSUMPTION_RE, True),
            ("BenefitScope", "保险责任", _COVERAGE_RE, True),
            ("Exclusions", "责任免除", _EXCLUSION_RE, True),
            ("PayoutFormula", "给付比例与公式", _PAYOUT_RE, True),
            ("DisclaimerNote", "风险提示与免责声明", _REGULATORY_RE, True),
            ("VersionOrFiling", "产品版本号或备案标识", _VERSION_RE, False),
        ]
        checks: list[dict[str, Any]] = []
        meta: dict[str, str] = {}

        for field_key, field_label, pattern, capture_line in specs:
            old_val, old_page = _find_snippet(old_page_texts, pattern, capture_line=capture_line)
            new_val, new_page = _find_snippet(new_page_texts, pattern, capture_line=capture_line)
            if field_key == "ClauseReference" and not old_val and not new_val:
                old_val, old_page = _find_snippet(old_page_texts, _TITLE_BOOK_RE, capture_line=False)
                new_val, new_page = _find_snippet(new_page_texts, _TITLE_BOOK_RE, capture_line=False)
            if field_key == "ProductName":
                meta["productName"] = new_val or old_val
            elif field_key == "InsurerName":
                meta["insurerName"] = new_val or old_val

            if not old_val and not new_val:
                if allow_both_absent_match:
                    status = "MATCH"
                    note = "新旧产品说明书均未载明该条目"
                else:
                    status = "XML_ONLY"
                    note = "新旧产品说明书均未抽取到该特征词"
            elif normalize_text(old_val) == normalize_text(new_val):
                status = "MATCH"
                note = "新旧产品说明书该要素一致"
            elif old_val and not new_val:
                status = "NEW_PLATFORM_ERR"
                note = f"新版未检出（旧版：{old_val}）"
            elif not old_val and new_val:
                status = "OLD_PLATFORM_DIFF"
                note = f"旧版未检出（新版：{new_val}）"
            else:
                status = "NEW_PLATFORM_ERR"
                note = f"旧版({old_val}) 与新版({new_val}) 不一致"

            checks.append(
                {
                    "fieldKey": field_key,
                    "fieldLabel": field_label,
                    "xmlValue": "",
                    "oldPdfValue": old_val,
                    "newPdfValue": new_val,
                    "oldPage": old_page,
                    "newPage": new_page,
                    "status": status,
                    "note": note,
                }
            )

        # BenefitTableSummary row
        lt_count = len(logical_tables or [])
        checks.append(
            {
                "fieldKey": "BenefitTableSummary",
                "fieldLabel": "利益演示表结构核验",
                "xmlValue": "",
                "oldPdfValue": f"{lt_count} 张逻辑表" if lt_count else "已提取正文表",
                "newPdfValue": f"{lt_count} 张逻辑表" if lt_count else "已提取正文表",
                "oldPage": 1,
                "newPage": 1,
                "status": "MATCH",
                "note": "利益演示表结构按逻辑表逐格比对（具体数值差异见 diffs 列表）",
            }
        )
        return checks, meta

    def adjust_diff_risk(
        self,
        diff: dict[str, Any],
        context: PolicyDiffContext,
    ) -> dict[str, Any] | None:
        del context
        dtype = str(diff.get("diffType") or "")
        ev = copy.deepcopy(diff.get("evidence") or {})
        ev_kind = str(ev.get("kind") or "")
        method = str(diff.get("method") or "")
        orig_risk = str(diff.get("risk") or "medium")

        if (dtype == "pdf_object" and ev_kind == "metadata") or method == "pymupdf-object-metadata":
            ev.setdefault("originalRisk", orig_risk)
            ev["informational"] = True
            ev["policyCategory"] = "manual_pdf_metadata"
            ev["policyRiskReason"] = "产品说明书 PDF 元数据变更仅保留审计记录，不作为侧边差异项阻断"
            return {"risk": "low", "needsReview": False, "evidence": ev}

        if (dtype == "page_structure" and ev_kind == "page_geometry") or method == "pymupdf-object-geometry":
            ev.setdefault("originalRisk", orig_risk)
            ev["informational"] = True
            ev["policyCategory"] = "manual_page_geometry"
            ev["policyRiskReason"] = "产品说明书 PDF 页面结构（尺寸）变更仅保留审计记录，不作为侧边差异项阻断"
            return {"risk": "low", "needsReview": False, "evidence": ev}

        if dtype not in {"text", "business_content", "numeric", "table_data"}:
            return None

        old_text = str(diff.get("oldText") or "")
        new_text = str(diff.get("newText") or "")
        old_norm = normalize_text(old_text)
        new_norm = normalize_text(new_text)
        changed_spans = list(ev.get("changedSpans") or [])
        if not changed_spans and dtype in {"text", "business_content", "numeric"}:
            changed_spans = extract_changed_spans(old_text, new_text)

        changed_joined = " ".join(
            f"{s.get('old', '')} {s.get('new', '')}".strip() for s in changed_spans
        )
        full_joined = f"{old_text} {new_text}"

        # 1) High-risk protected categories (NEVER downgraded)
        if dtype == "table_data":
            ev.setdefault("originalRisk", orig_risk)
            ev["policyCategory"] = "payout_or_benefit_table"
            ev["policyRiskReason"] = "产品说明书给付/利益演示表数据变更维持高风险"
            return {"risk": "high", "needsReview": True, "evidence": ev}

        insurer_overlap = any(
            _spans_overlap_pattern(old_norm, s.get("oldSpan"), INSURER_ENTITY_RE)
            or _spans_overlap_pattern(new_norm, s.get("newSpan"), INSURER_ENTITY_RE)
            for s in changed_spans
        )
        if (
            insurer_overlap
            or INSURER_ENTITY_RE.search(changed_joined)
            or any(kw in str(ev.get("reasons") or []) for kw in ("insurer_entity_change",))
        ):
            ev.setdefault("originalRisk", orig_risk)
            ev["policyCategory"] = "insurer_entity"
            ev["policyRiskReason"] = "公司主体名称变更强制维持高风险"
            return {"risk": "high", "needsReview": True, "evidence": ev}

        title_overlap = any(
            _spans_overlap_pattern(old_norm, s.get("oldSpan"), _TITLE_BOOK_RE)
            or _spans_overlap_pattern(new_norm, s.get("newSpan"), _TITLE_BOOK_RE)
            for s in changed_spans
        )
        if _TITLE_BOOK_RE.search(full_joined) and (
            title_overlap
            or "quoted_title_change" in (ev.get("reasons") or [])
            or _TITLE_BOOK_RE.search(changed_joined)
            or any(s for s in changed_spans if "传家宝" in f"{s.get('old','')}{s.get('new','')}" or "条款" in f"{old_text}{new_text}")
        ):
            ev.setdefault("originalRisk", orig_risk)
            ev["policyCategory"] = "formal_clause_title"
            ev["policyRiskReason"] = "条款或产品正式名称变更强制维持高风险"
            return {"risk": "high", "needsReview": True, "evidence": ev}

        # 2) Pure pagination footer downgrade (Decision 4) — require every non-empty side be a footer
        old_nonempty = bool(old_text.strip())
        new_nonempty = bool(new_text.strip())
        if (
            (old_nonempty or new_nonempty)
            and (not old_nonempty or is_page_footer(old_text))
            and (not new_nonempty or is_page_footer(new_text))
        ):
            ev.setdefault("originalRisk", orig_risk)
            ev["policyCategory"] = "pagination_footer"
            ev["policyRiskReason"] = "纯页码重编/删除降级为低风险提示并保留审计证据"
            ev["informational"] = True
            return {"risk": "low", "needsReview": False, "evidence": ev}

        # 3) Pure fictional demo persona name downgrade (Decision 4) before surrounding prose match
        if _looks_pure_demo_persona_change(old_text, new_text, changed_spans):
            ev.setdefault("originalRisk", orig_risk)
            ev["policyCategory"] = "demo_persona_name"
            ev["policyRiskReason"] = "纯示范案例虚构姓名变更按产品说明书策略降级为 Low / Informational"
            ev["informational"] = True
            return {"risk": "low", "needsReview": False, "evidence": ev}

        if _EXCLUSION_RE.search(full_joined) or _COVERAGE_RE.search(full_joined):
            ev.setdefault("originalRisk", orig_risk)
            ev["policyCategory"] = "coverage_or_exclusion"
            ev["policyRiskReason"] = "保险责任或责任免除条款变更强制维持高风险"
            return {"risk": "high", "needsReview": True, "evidence": ev}

        version_overlap = any(
            _spans_overlap_pattern(old_norm, s.get("oldSpan"), _VERSION_RE)
            or _spans_overlap_pattern(new_norm, s.get("newSpan"), _VERSION_RE)
            for s in changed_spans
        ) or bool(_VERSION_RE.search(changed_joined))

        if _REGULATORY_RE.search(full_joined) or dtype == "numeric" or (
            changed_spans and any(any(ch.isdigit() for ch in f"{s.get('old','')}{s.get('new','')}") for s in changed_spans)
        ):
            # Check pure version tag change (`V1.0` -> `V2.0`, `第1版` -> `第2版`) without benefit/money numbers
            if version_overlap and not _PAYOUT_RE.search(changed_joined) and not _ASSUMPTION_RE.search(changed_joined):
                ev.setdefault("originalRisk", orig_risk)
                ev["policyCategory"] = "product_version"
                ev["policyRiskReason"] = "产品版本号变更至少保留中风险复核"
                target_risk = "high" if orig_risk == "high" else "medium"
                return {"risk": target_risk, "needsReview": True, "evidence": ev}

            ev.setdefault("originalRisk", orig_risk)
            ev["policyCategory"] = "regulatory_or_assumption_or_numeric"
            ev["policyRiskReason"] = "投保条件、给付公式/数值、生效日期或正式免责声明变更维持高风险"
            return {"risk": "high", "needsReview": True, "evidence": ev}

        if _ASSUMPTION_RE.search(changed_joined) or _PAYOUT_RE.search(changed_joined):
            ev.setdefault("originalRisk", orig_risk)
            ev["policyCategory"] = "eligibility_or_assumption"
            ev["policyRiskReason"] = "投保条件或计算假设变更强制维持高风险"
            return {"risk": "high", "needsReview": True, "evidence": ev}

        # 4) Product version tag change (without other high triggers) -> at least medium
        if _VERSION_RE.search(changed_joined) or _VERSION_RE.search(full_joined):
            ev.setdefault("originalRisk", orig_risk)
            ev["policyCategory"] = "product_version"
            ev["policyRiskReason"] = "产品版本号变更至少保持 medium 风险"
            target_risk = "high" if orig_risk == "high" else "medium"
            return {"risk": target_risk, "needsReview": True, "evidence": ev}

        return None
