"""PolicyContractPolicy: lossless migration of electronic insurance policy rules."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from app.services.doc_policies.base import BaseDocumentPolicy, DocumentIdentity

POLICY_CONTRACT_PATTERNS: list[tuple[str, str, list[str]]] = [
    (
        "ContNo",
        "保单合同号",
        [
            r"保险合同编号[：:][^\S\n]*([A-Za-z0-9]{8,25})",
            r"保单合同[号编码]*[：:][^\S\n]*([A-Za-z0-9]{8,25})",
            r"合同编码[：:][^\S\n]*([A-Za-z0-9]{8,25})",
            r"(?<!投)保单号[：:][^\S\n]*([A-Za-z0-9]{8,25})",
        ],
    ),
    (
        "PrtNo",
        "投保单印刷号",
        [
            r"投保单印刷号[为：:\s]*([A-Za-z0-9]{8,25})",
            r"投保单号[：:][^\S\n]*([A-Za-z0-9]{8,25})",
            r"印刷[单]*号[：:][^\S\n]*([A-Za-z0-9]{8,25})",
        ],
    ),
    (
        "AppntName",
        "投保人姓名",
        [
            r"投保人姓名[：:][^\S\n]*([^\s（(：:\d][^\s（(：:]{0,20}?)(?=性别|证件|\s|$)",
            r"投保人[：:][^\S\n]+([^\s（(：:\d][^\s（(：:]{0,20}?)(?=性别|证件|\s|$)",
        ],
    ),
    (
        "AppntIDNo",
        "投保人证件号码",
        [
            r"投保人[^\n]{0,45}证件(?:类型及)?号码[：:\s]*(?:身份证|护照)?[^\S\n]*([0-9Xx*]{8,22})",
            r"证件(?:类型及)?号码[：:\s]*(?:身份证|护照)?[^\S\n]*([0-9Xx*]{8,22})",
        ],
    ),
    (
        "InsuredName",
        "被保险人姓名",
        [
            r"被保险人姓名[：:][^\S\n]*([^\s(（：:\d][^\s(（：:]{0,20}?)(?=性别|证件|与投保人|\s|$)",
            r"被保险人[：:][^\S\n]+([^\s(（：:\d][^\s(（：:]{0,20}?)(?=性别|证件|与投保人|\s|$)",
            r"被保人[：:][^\S\n]+([^\s(（：:\d][^\s(（：:]{0,20}?)(?=性别|证件|与投保人|\s|$)",
        ],
    ),
    (
        "InsuredIDNo",
        "被保险人证件号码",
        [
            r"被保险人[^\n]{0,45}证件(?:类型及)?号码[：:\s]*(?:身份证|护照)?[^\S\n]*([0-9Xx*]{8,22})",
            r"被保险人证件[：:\s]*(?:身份证|护照)?[^\S\n]*([0-9Xx*]{8,22})",
        ],
    ),
    (
        "RiskName",
        "主险产品名称",
        [
            r"投保险种[：:][^\S\n]+([^\s(（\d：:][^\s：:]{2,30})",
            r"主险产品[：:][^\S\n]+([^\s(（\d：:][^\s：:]{2,30})",
            r"险种名称[：:][^\S\n]+(?!基本|每期|保险期间|投保人)([^\s(（\d：:][^\s：:]{2,30})",
        ],
    ),
    (
        "Amnt",
        "基本保险金额",
        [
            r"基本保险金额(?:[（(][^）)]*[）)])?[：:][^\S\n]*([A-Za-z¥￥]*[0-9,]+\.[0-9]{2}|[A-Za-z¥￥0-9,.]+)",
        ],
    ),
    (
        "PayIntv",
        "交费方式",
        [
            r"交费方式[：:][^\S\n]*(一次交清|趸交|年交|半年交|季交|月交)",
            r"交费频率[：:][^\S\n]*(一次交清|趸交|年交|半年交|季交|月交)",
        ],
    ),
    (
        "PayYears",
        "交费期间",
        [
            r"交费(?:期间|年期)[：:][^\S\n]*(一次交清|趸交|[0-9]{1,2}\s*年|至[0-9]{1,3}\s*周?岁)",
            r"交费(?:期间|年期)[^\S\n]+(一次交清|趸交|[0-9]{1,2}\s*年|至[0-9]{1,3}\s*周?岁)",
        ],
    ),
    (
        "Years",
        "保险期间",
        [
            r"(?:保险期间|保障期间)[：:][^\S\n]*(被保险人终身|保至终身|终身|[0-9]{1,3}\s*年(?:期)?|至\s*[0-9]{1,3}\s*周?岁)",
            r"(?:保险期间|保障期间)[^\S\n]+(被保险人终身|保至终身|终身|[0-9]{1,3}\s*年(?:期)?|至\s*[0-9]{1,3}\s*周?岁)",
        ],
    ),
    (
        "ShiftPremAndPrem",
        "首期保险费合计",
        [
            r"首期保险费合计(?:[（(][^）)]*[）)])?[：:][^\S\n]*([^\n]{1,60})",
            r"首期总保费[：:][^\S\n]*([¥￥0-9,.]+(?:[^\S\n]*元)?)",
        ],
    ),
    (
        "CValiDate",
        "合同生效日期",
        [
            r"合同生效日[期]?[：:][^\S\n]*([0-9]{4}[-年/][0-9]{1,2}[-月/][0-9]{1,2}日?[零时]*)",
            r"生效日[期]?[：:][^\S\n]*([0-9]{4}[-年/][0-9]{1,2}[-月/][0-9]{1,2}日?[零时]*)",
        ],
    ),
    (
        "AppntBankAccNo",
        "银行账号",
        [r"银行账号[：:][^\S\n]*([0-9*]{8,30})", r"账号[：:][^\S\n]*([0-9*]{8,30})"],
    ),
    (
        "BnfNames",
        "身故受益人",
        [r"身故受益人[：:][^\S\n]*([^\n：:]{2,40})", r"受益人[：:][^\S\n]*([^\n：:]{2,40})"],
    ),
]

_POLICY_NO_FALLBACK_RE = re.compile(r"(20\d{10,20}|[A-Z]{2,4}\d{8,18})")


def _norm(value: str) -> str:
    return re.sub(r"[\s\u00A0]+", "", value or "").strip()


def canonicalize_policy_field_value(field_key: str, val: str) -> str:
    norm = re.sub(r"[。，、；.,;]+$", "", _norm(val))
    if not norm:
        return ""
    if field_key == "PayIntv":
        if norm in ("一次交清", "趸交", "一次缴清", "一次性交清", "0"):
            return "一次交清"
        if norm in ("年交", "年缴", "按年交纳", "12"):
            return "年交"
        if norm in ("半年交", "半年缴", "6"):
            return "半年交"
        if norm in ("季交", "季缴", "3"):
            return "季交"
        if norm in ("月交", "月缴", "1"):
            return "月交"
    if field_key == "Years":
        if norm in ("终身", "被保险人终身", "保至终身", "至终身"):
            return "终身"
        age_m = re.match(
            r"^(?:保?至)?(?:被保险人)?(?:年满)?(\d{1,3})周?岁(?:后的首个(?:保单|保险)周年日(?:零时)?)?$",
            norm,
        )
        if age_m:
            return f"至{age_m.group(1)}周岁"
        yr_m = re.match(r"^(\d{1,3})年(?:期)?$", norm)
        if yr_m:
            return f"{yr_m.group(1)}年"
    if field_key == "PayYears":
        if norm in ("一次交清", "趸交", "一次缴清", "一次性交清"):
            return "一次交清"
        yr_m = re.match(r"^(\d{1,2})年(?:交|期)?$", norm)
        if yr_m:
            return f"{yr_m.group(1)}年"
        age_m = re.match(r"^(?:交?至)?(?:被保险人)?(?:年满)?(\d{1,3})周?岁$", norm)
        if age_m:
            return f"至{age_m.group(1)}周岁"
    return norm


def _is_product_guide_option_list(s: str) -> bool:
    norm = _norm(s)
    return bool(
        re.search(r"^[一二三四五六七八九十]+、", norm)
        or ("、" in norm and ("年交" in norm or "一次交清" in norm))
    )


def extract_policy_field_from_pages(
    pages: list[tuple[int, str]],
    patterns: list[str],
    field_key: str = "",
) -> tuple[str, int]:
    """Extract an electronic policy core field using schedule-table heuristics and regex fallbacks."""
    if field_key == "Amnt":
        for page_no, text in pages:
            lines = text.splitlines()
            for i, line in enumerate(lines):
                if "基本保险金额" in line:
                    for j in range(i, min(i + 6, len(lines))):
                        cand = lines[j]
                        if j == i and not re.search(r"[0-9]", cand):
                            continue
                        amt_m = re.search(
                            r"(?:RMB|CNY|¥|￥)\s*[0-9,]+\.\d{2}|(?:RMB|CNY|¥|￥)\s*[0-9]+(?:\.\d{1,2})?",
                            cand,
                            re.IGNORECASE,
                        )
                        if amt_m:
                            return re.sub(r"\s+", "", amt_m.group(0)), page_no

    if field_key == "PayYears":
        for page_no, text in pages:
            lines = text.splitlines()
            for i, line in enumerate(lines):
                if re.search(r"交费(?:期间|年期)", line):
                    for j in range(i + 1, min(i + 6, len(lines))):
                        cand = lines[j]
                        py_m = re.search(
                            r"(一次交清|趸交|—————————|[0-9]{1,2}\s*年(?=(?:\s*(?:年|月|季|半年)?交|\s|$))|至\s*[0-9]{1,3}\s*周?岁)",
                            cand,
                        )
                        if py_m:
                            return re.sub(r"\s+", "", py_m.group(1)), page_no

    if field_key == "Years":
        for page_no, text in pages:
            lines = text.splitlines()
            for i, line in enumerate(lines):
                if re.search(r"(?:保险期间|保障期间)", line) and not re.search(r"[。；]", line):
                    for j in range(i + 1, min(i + 6, len(lines))):
                        cand = lines[j]
                        if re.search(r"首期保险费|特别约定", cand):
                            break
                        yr_m = re.search(
                            r"(被保险人终身|保至终身|终身|至\s*[0-9]{1,3}\s*周?岁)(?=\s|RMB|¥|￥|[0-9]|一次交清|趸交|$)",
                            cand,
                        )
                        if yr_m:
                            return re.sub(r"\s+", "", yr_m.group(1)), page_no
                        all_periods = [
                            re.sub(r"\s+", "", m.group(1))
                            for m in re.finditer(
                                r"(?<![0-9.])([0-9]{1,3}\s*年)(?!\s*[0-9]{1,2}\s*月)",
                                cand,
                            )
                        ]
                        if len(all_periods) >= 2 or (
                            len(all_periods) == 1 and re.search(r"一次交清|趸交", cand)
                        ):
                            return all_periods[0], page_no

    if field_key == "PayIntv":
        for page_no, text in pages:
            for line in text.splitlines():
                if _is_product_guide_option_list(line):
                    continue
                for rx in patterns:
                    match = re.search(rx, line)
                    if match and match.group(1):
                        val = re.sub(r"[。，、；.,;]+$", "", match.group(1).strip())
                        if val and not re.fullmatch(
                            r"[(（]?空白[)）]?|以下空白|本栏以下空白|无|[-—/]+", _norm(val)
                        ):
                            return val, page_no
        for page_no, text in pages:
            lines = text.splitlines()
            for i, line in enumerate(lines):
                if re.search(r"交费(?:频率|方式)", line) and not re.search(r"[。；]", line):
                    for j in range(i, min(i + 6, len(lines))):
                        cand = lines[j]
                        if j == i and not re.search(r"一次交清|趸交|年交|半年交|季交|月交", cand):
                            continue
                        cleaned = re.sub(
                            r"□\s*(?:一次交清|趸交|年交|半年交|季交|月交|其他[_—\s]*)",
                            " ",
                            cand,
                        )
                        pi_m = re.search(
                            r"(?:^|\s|[✓✔☑√R]|年)(一次交清|趸交|年交|半年交|季交|月交)(?=\s|$)",
                            cleaned,
                        )
                        if pi_m:
                            return pi_m.group(1).strip(), page_no
        for page_no, text in pages:
            lines = text.splitlines()
            for i, line in enumerate(lines):
                ctx = " ".join(lines[max(0, i - 2) : i + 2])
                if re.search(r"交费(?:期间|年期)", line) and re.search(
                    r"险种名称|基本保险金额|每期保险费", ctx
                ):
                    for j in range(i + 1, min(i + 6, len(lines))):
                        cand = lines[j]
                        if re.search(r"一次交清|趸交", cand):
                            return "一次交清", page_no
                        m = re.search(
                            r"(?:^|\s)[0-9]{1,2}\s*年\s*(年交|半年交|季交|月交)?",
                            cand,
                        )
                        if m:
                            return (m.group(1) or "年交"), page_no

    if field_key == "RiskName":
        for page_no, text in pages:
            lines = text.splitlines()
            for i, line in enumerate(lines):
                if "险种名称" in line:
                    for j in range(i + 1, min(i + 6, len(lines))):
                        cand = lines[j]
                        rm = re.search(
                            r"(?:^(?:\d{4,8}|主险|附加险|险)?\s*)([^\s]+(?:终身寿险|年金保险|重大疾病保险|两全保险|意外伤害保险|医疗保险|养老年金保险|年金)(?:（[^）]+）|\([^)]+\))*)",
                            cand,
                        )
                        if rm:
                            r_name = re.sub(r"^保险(?=瑞众|华夏)", "", rm.group(1))
                            if not r_name.endswith("）") and j + 1 < len(lines):
                                next_m = re.search(r"(?:^|\s)(保险（[^）]+）)", lines[j + 1].strip())
                                if next_m:
                                    r_name += next_m.group(1)
                            return r_name, page_no

    if field_key == "AppntBankAccNo":
        for page_no, text in pages:
            lines = text.splitlines()
            for i, line in enumerate(lines):
                if "银行账号" in line:
                    inline_m = re.search(r"银行账号[：:\s]+([0-9*]{8,30})", line)
                    if inline_m:
                        return inline_m.group(1).strip(), page_no
                    for j in range(i + 1, min(i + 3, len(lines))):
                        cand = lines[j].strip()
                        acc_m = re.search(r"(?<![0-9])([0-9*]{10,30})(?![0-9])", cand)
                        if acc_m:
                            return acc_m.group(1).strip(), page_no

    for page_no, text in pages:
        for line in text.splitlines():
            if field_key in ("PayIntv", "Years", "PayYears") and _is_product_guide_option_list(
                line
            ):
                continue
            for rx in patterns:
                match = re.search(rx, line)
                if match and match.group(1):
                    val = re.sub(r"[。，、；.,;]+$", "", match.group(1).strip())
                    if val and not re.fullmatch(
                        r"[(（]?空白[)）]?|以下空白|本栏以下空白|无|[-—/]+", _norm(val)
                    ):
                        return val, page_no
        for rx in patterns:
            for match in re.finditer(rx, text):
                if not match.group(1):
                    continue
                line_start = text.rfind("\n", 0, match.start()) + 1
                line_end = text.find("\n", match.start())
                hit_line = text[line_start : None if line_end < 0 else line_end]
                if field_key in ("PayIntv", "Years", "PayYears") and _is_product_guide_option_list(
                    hit_line
                ):
                    continue
                val = re.sub(r"[。，、；.,;]+$", "", match.group(1).strip())
                if val and not re.fullmatch(
                    r"[(（]?空白[)）]?|以下空白|本栏以下空白|无|[-—/]+", _norm(val)
                ):
                    return val, page_no

    return "", 1


def extract_policy_core_checks(
    *,
    policy_no: str,
    old_pages: list[tuple[int, str]],
    new_pages: list[tuple[int, str]],
    allow_both_absent_match: bool = False,
) -> tuple[list[dict[str, Any]], str, str, str]:
    """Exact 15-field policy contract extraction & comparison preserved from batch_verify."""
    checks: list[dict[str, Any]] = []
    product_name = ""
    applicant_name = ""
    prt_no = ""

    for field_key, field_label, patterns in POLICY_CONTRACT_PATTERNS:
        old_val, old_page = extract_policy_field_from_pages(old_pages, patterns, field_key)
        new_val, new_page = extract_policy_field_from_pages(new_pages, patterns, field_key)

        if field_key == "ContNo":
            if policy_no:
                if not old_val and any(policy_no in text for _, text in old_pages):
                    old_val = policy_no
                if not new_val and any(policy_no in text for _, text in new_pages):
                    new_val = policy_no
            if not old_val and not new_val:
                old_val = policy_no
                new_val = policy_no
                note = "按文件名合同号归集（正文未匹配保单号标签）"
            else:
                note = "核心保单号核对"
            old_norm, new_norm = _norm(old_val), _norm(new_val)
            if old_norm != new_norm:
                status = "NEW_PLATFORM_ERR"
                note = f"打印服务商({old_val or '未检出'}) 与打印平台({new_val or '未检出'}) 不一致"
            else:
                status = "MATCH"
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
            continue

        if field_key == "RiskName":
            product_name = new_val or old_val
        elif field_key == "AppntName":
            applicant_name = new_val or old_val
        elif field_key == "PrtNo":
            prt_no = new_val or old_val

        if not old_val and not new_val:
            if allow_both_absent_match:
                checks.append(
                    {
                        "fieldKey": field_key,
                        "fieldLabel": field_label,
                        "xmlValue": "",
                        "oldPdfValue": "",
                        "newPdfValue": "",
                        "oldPage": 1,
                        "newPage": 1,
                        "status": "MATCH",
                        "note": "打印服务商与打印平台 PDF 均未载明该字段（全文已覆盖验证）",
                    }
                )
            else:
                checks.append(
                    {
                        "fieldKey": field_key,
                        "fieldLabel": field_label,
                        "xmlValue": "",
                        "oldPdfValue": "",
                        "newPdfValue": "",
                        "oldPage": 1,
                        "newPage": 1,
                        "status": "BOTH_DIFF",
                        "note": "打印服务商与打印平台 PDF 均未检出该字段，无法判定一致",
                    }
                )
            continue

        old_norm = canonicalize_policy_field_value(field_key, old_val)
        new_norm = canonicalize_policy_field_value(field_key, new_val)
        if old_norm == new_norm:
            status = "MATCH"
            note = "打印服务商与打印平台 PDF 抽取一致"
        elif old_val and not new_val:
            status = "NEW_PLATFORM_ERR"
            note = f"打印平台 PDF 未检出该字段（打印服务商：{old_val}）"
        elif not old_val and new_val:
            status = "OLD_PLATFORM_DIFF"
            note = f"打印服务商 PDF 未检出该字段（打印平台：{new_val}）"
        else:
            status = "NEW_PLATFORM_ERR"
            note = f"打印服务商({old_val}) 与打印平台({new_val}) 不一致"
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

    return checks, product_name, applicant_name, prt_no


def _doc_sample_text(doc: dict[str, Any], max_pages: int = 4) -> str:
    pages = (doc.get("pages") or [])[:max_pages]
    parts: list[str] = []
    for p in pages:
        txt = str(p.get("lineText") or p.get("rawText") or "")
        if txt:
            parts.append(txt)
    return "\n".join(parts)


class PolicyContractPolicy(BaseDocumentPolicy):
    """Electronic insurance policy strategy preserving 100% Track A3 parity."""

    policy_id = "policy_contract"
    policy_version = "1.0.0"
    display_name = "电子保单"
    prompt_namespace = "policy_contract"
    alignment_mode_preference = "auto"

    def detect_confidence(
        self,
        old_doc: dict[str, Any],
        new_doc: dict[str, Any],
        old_name: str = "",
        new_name: str = "",
    ) -> float:
        sample = f"{old_name} {new_name}\n{_doc_sample_text(old_doc)}\n{_doc_sample_text(new_doc)}"
        if not sample.strip():
            return 0.0
        strong_hits = sum(
            1
            for kw in (
                "保险合同编号",
                "投保单印刷号",
                "投保单号",
                "首期保险费合计",
                "身故受益人",
                "合同生效日",
                "投保人姓名",
                "被保险人姓名",
            )
            if kw in sample
        )
        medium_hits = sum(
            1
            for kw in ("保单号", "电子保单", "保险单", "投保人", "被保险人", "现金价值", "保险期间")
            if kw in sample
        )
        score = min(1.0, 0.28 * strong_hits + 0.10 * medium_hits)
        if "产品说明书" in sample:
            concrete_contract_hits = sum(
                1
                for kw in ("保险合同编号", "投保单印刷号", "投保人姓名：", "被保险人姓名：", "保单号：", "电子保单号：")
                if kw in sample
            )
            if concrete_contract_hits == 0:
                score = max(0.0, score - 0.50)
        return round(score, 4)

    def extract_document_identity(
        self,
        old_doc: dict[str, Any],
        new_doc: dict[str, Any],
        old_name: str = "",
        new_name: str = "",
    ) -> DocumentIdentity:
        old_pages = [
            (int(p["pageNumber"]), str(p.get("lineText") or p.get("rawText") or ""))
            for p in (old_doc.get("pages") or [])
        ]
        new_pages = [
            (int(p["pageNumber"]), str(p.get("lineText") or p.get("rawText") or ""))
            for p in (new_doc.get("pages") or [])
        ]
        cont_old, _ = extract_policy_field_from_pages(old_pages, POLICY_CONTRACT_PATTERNS[0][2], "ContNo")
        cont_new, _ = extract_policy_field_from_pages(new_pages, POLICY_CONTRACT_PATTERNS[0][2], "ContNo")
        risk_old, _ = extract_policy_field_from_pages(old_pages, POLICY_CONTRACT_PATTERNS[6][2], "RiskName")
        risk_new, _ = extract_policy_field_from_pages(new_pages, POLICY_CONTRACT_PATTERNS[6][2], "RiskName")
        prt_old, _ = extract_policy_field_from_pages(old_pages, POLICY_CONTRACT_PATTERNS[1][2], "PrtNo")
        prt_new, _ = extract_policy_field_from_pages(new_pages, POLICY_CONTRACT_PATTERNS[1][2], "PrtNo")

        policy_no = cont_new or cont_old
        if not policy_no:
            for candidate in (new_name, old_name):
                m = _POLICY_NO_FALLBACK_RE.search(candidate or "")
                if m:
                    policy_no = m.group(1)
                    break
        doc_key = policy_no or Path(new_name or old_name or "policy").stem[:120]
        product_name = risk_new or risk_old
        prt_no = prt_new or prt_old
        secondary = {}
        if prt_no:
            secondary["prtNo"] = prt_no
        if product_name:
            secondary["productName"] = product_name
        return DocumentIdentity(
            document_type=self.policy_id,
            document_key=doc_key,
            policy_no=policy_no,
            display_title=product_name or policy_no or doc_key,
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
        del logical_tables
        checks, product_name, applicant_name, prt_no = extract_policy_core_checks(
            policy_no=policy_no,
            old_pages=old_page_texts,
            new_pages=new_page_texts,
            allow_both_absent_match=allow_both_absent_match,
        )
        return checks, {
            "productName": product_name,
            "applicantName": applicant_name,
            "prtNo": prt_no,
        }
