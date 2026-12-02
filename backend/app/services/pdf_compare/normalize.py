from __future__ import annotations

import difflib
import re
import unicodedata
from typing import Any

# 只折叠空白和全半角标点。比较用规范化文本，对外仍保留原始文本。
_PUNCT = str.maketrans(
    {
        "，": ",",
        "。": ".",
        "：": ":",
        "；": ";",
        "（": "(",
        "）": ")",
        "【": "[",
        "】": "]",
        "“": '"',
        "”": '"',
        "‘": "'",
        "’": "'",
        "－": "-",
        "—": "-",
        "–": "-",
        "　": " ",
    }
)

# Windows legacy symbol / Wingdings PUA codepoint -> canonical Unicode symbol mapping.
# Strictly restricted to known symbol glyphs; raw text is ALWAYS preserved separately.
_PUA_BULLET_MAP: dict[str, str] = {
    "\uf0d8": "➢",
    "\uf0d9": "➣",
    "\uf0da": "➤",
    "\uf0b7": "•",
    "\uf06c": "●",
    "\uf0a7": "▪",
    "\uf06e": "■",
    "\uf071": "❑",
    "\uf075": "❖",
    "\uf076": "❖",
    "\uf0a8": "□",
    "\uf0fc": "✓",
    "\uf0fe": "☑",
    "\uf0fb": "✗",
    "\uf0e0": "☞",
}
_PUA_EXTRA_SYMBOL_MAP: dict[str, str] = {
    "\uf02d": "-",
    "\uf0b0": "°",
    "\uf0b1": "±",
    "\uf0b4": "×",
    "\uf0b8": "÷",
    "\uf0a3": "≤",
    "\uf0b3": "≥",
}
_PUA_SYMBOL_MAP: dict[str, str] = {**_PUA_BULLET_MAP, **_PUA_EXTRA_SYMBOL_MAP}
_SYMBOL_FONT_RE = re.compile(r"wingding|webding|symbol|dingbat|mt-?extra|marlett", re.IGNORECASE)
_READABLE_CORE_RE = re.compile(r"[\u4e00-\u9fffA-Za-z0-9]")

_AMOUNT = re.compile(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+\.\d+")
_DATE = re.compile(r"\d{4}[-/.年]\d{1,2}[-/.月]\d{1,2}日?")
_LONG_ID = re.compile(r"(?<!\d)\d{6,}(?:[Xx])?(?!\d)")
_BUSINESS = re.compile(r"保单|合同|投保|被保险|受益|保险费|保费|现金价值|证件|姓名|保险金额|保额")

# A2-5: Patterns for changed-substring entity/business/footer risk grading
INSURER_ENTITY_RE = re.compile(
    r"(?:[\u4e00-\u9fff]{2,10})?(?:人寿|财险|财产|健康|养老|再)?保险(?:股份)?有限(?:责任)?公司|[\u4e00-\u9fff]{2,12}有限公司"
)
BUSINESS_KV_LABEL_RE = re.compile(
    r"^\s*(?:投保人|被保险人|受益人|投保产品|险种|主险|附加险|保单号|合同号|保险公司|代理人|姓名|性别|年龄|证件|住所|地址|生效日|保险期间|交费方式|交费期间|保障责任|特别约定)[^：:]{0,6}[：:]"
)
SUBSTANTIVE_TERM_RE = re.compile(
    r"(?:保单|合同|险种|保费|保险费|保额|受益人|被保险人|投保人|条款|产品说明书|责任|免除|除外|等待期|犹豫期|理赔|赔付|免赔|给付|身故|全残|现金价值|到达年龄|基本保险金额|交费|退还|扣除|工本费|费率|比例|限额|每年|按年|按月|每月|免息|利息|生效|终止|解除|约定|未满|已满|不含|之前|之后|以上|以下|以内|以外|较大者|较小者|不得|应当|必须|不能|无需|无效|有效|waiting|coverage|beneficiary|insured|policyholder|exclusion|premium|deductible|termination|effective|claim|liability|rate|monthly|annual|interest)",
    re.IGNORECASE,
)
NEGATION_TOKEN_RE = re.compile(r"(?:不|非|无|免|否|除)")
PAGE_FOOTER_RE = re.compile(
    r"^(?:第\s*\d+\s*页(?:\s*[,，/／]\s*共\s*\d+\s*页)?|共\s*\d+\s*页|page\s*\d+(?:\s*(?:of|/)\s*\d+)?|[-—–]\s*\d+\s*[-—–]|\d+\s*/\s*\d+)$",
    re.IGNORECASE,
)


def is_page_footer(value: str) -> bool:
    norm = normalize_text(value)
    if not norm:
        return False
    return bool(PAGE_FOOTER_RE.fullmatch(norm))


def normalize_pua_text(
    value: str,
    fonts: list[str] | set[str] | tuple[str, ...] | None = None,
) -> tuple[str, list[dict[str, Any]]]:
    """Deterministically normalize known Wingdings/Symbol PUA bullets & symbols while guarding against CMap corruption."""
    text = value or ""
    if not text or not any(0xE000 <= ord(ch) <= 0xF8FF for ch in text):
        return text, []

    matched_symbol_fonts = [str(f) for f in (fonts or []) if _SYMBOL_FONT_RE.search(str(f))]
    non_ws = [ch for ch in text if not ch.isspace()]
    pua_chars = [ch for ch in non_ws if 0xE000 <= ord(ch) <= 0xF8FF]
    non_symbol_pua = [ch for ch in pua_chars if ch not in _PUA_SYMBOL_MAP]

    # Guard against ToUnicode / CMap corruption (e.g. ADV-VAL-002):
    # never normalize arbitrary PUA streams that carry damaged body text.
    if not matched_symbol_fonts:
        if non_symbol_pua:
            return text, []
        non_bullet_pua = [ch for ch in pua_chars if ch not in _PUA_BULLET_MAP]
        if len(non_bullet_pua) >= 2:
            return text, []
        if len(non_ws) >= 4 and (len(pua_chars) / float(len(non_ws))) >= 0.35:
            return text, []

    out_chars: list[str] = []
    mappings: list[dict[str, Any]] = []
    has_readable_body = bool(_READABLE_CORE_RE.search(text))
    n = len(text)

    for idx, ch in enumerate(text):
        code = ord(ch)
        if not (0xE000 <= code <= 0xF8FF):
            out_chars.append(ch)
            continue
        mapped = _PUA_SYMBOL_MAP.get(ch)
        if not mapped:
            out_chars.append(ch)
            continue

        allow = False
        if matched_symbol_fonts:
            # Allow known symbol codepoints when the block/span declares a symbol font,
            # except reject suspicious runs where the whole string is corrupted non-symbol PUA.
            if not (len(non_symbol_pua) >= 2 and not has_readable_body):
                allow = True
        elif ch in _PUA_BULLET_MAP:
            # Without font metadata (e.g. standalone string normalization), allow ONLY a leading line/string bullet
            # followed by readable body text.
            at_line_start = idx == 0 or text[idx - 1] == "\n" or all(c in " \t" for c in text[text.rfind("\n", 0, idx) + 1 : idx])
            tail = text[idx + 1 :] if idx + 1 < n else ""
            if at_line_start and _READABLE_CORE_RE.search(tail):
                allow = True

        if not allow:
            out_chars.append(ch)
            continue

        out_chars.append(mapped)
        mappings.append(
            {
                "raw": ch,
                "codepoint": f"U+{code:04X}",
                "mapped": mapped,
                "mappedCodepoint": f"U+{ord(mapped):04X}",
                "font": matched_symbol_fonts[0] if matched_symbol_fonts else "",
                "category": "pua_bullet" if ch in _PUA_BULLET_MAP else "pua_symbol",
            }
        )

    return "".join(out_chars), mappings


def normalize_text(value: str) -> str:
    pua_fixed, _ = normalize_pua_text(value or "")
    text = unicodedata.normalize("NFKC", pua_fixed)
    text = text.translate(_PUNCT)
    text = text.replace("\u00a0", " ").replace("\u200b", "")
    text = re.sub(r"\s+", "", text)
    return text.strip()


def normalize_text_with_pua(
    value: str,
    fonts: list[str] | set[str] | tuple[str, ...] | None = None,
) -> tuple[str, list[dict[str, Any]]]:
    pua_fixed, mappings = normalize_pua_text(value or "", fonts=fonts)
    text = unicodedata.normalize("NFKC", pua_fixed)
    text = text.translate(_PUNCT)
    text = text.replace("\u00a0", " ").replace("\u200b", "")
    text = re.sub(r"\s+", "", text)
    return text.strip(), mappings


def summarize_pua_mappings(mappings: list[dict[str, Any]]) -> list[dict[str, Any]]:
    counts: dict[tuple[str, str, str, str, str], int] = {}
    for m in mappings:
        key = (
            str(m.get("raw") or ""),
            str(m.get("codepoint") or ""),
            str(m.get("mapped") or ""),
            str(m.get("mappedCodepoint") or ""),
            str(m.get("font") or ""),
        )
        counts[key] = counts.get(key, 0) + 1
    out: list[dict[str, Any]] = []
    for (raw, cp, mapped, mcp, font), cnt in counts.items():
        out.append(
            {
                "raw": raw,
                "codepoint": cp,
                "mapped": mapped,
                "mappedCodepoint": mcp,
                "font": font,
                "category": "pua_bullet" if raw in _PUA_BULLET_MAP else "pua_symbol",
                "count": cnt,
            }
        )
    return out


def extract_changed_spans(
    old_text: str,
    new_text: str,
    *,
    old_fonts: list[str] | set[str] | tuple[str, ...] | None = None,
    new_fonts: list[str] | set[str] | tuple[str, ...] | None = None,
) -> list[dict[str, Any]]:
    """Extract normalized changed substrings between two strings for substring-level risk analysis."""
    old_n, _ = normalize_text_with_pua(old_text or "", fonts=old_fonts)
    new_n, _ = normalize_text_with_pua(new_text or "", fonts=new_fonts)
    if not old_n and not new_n:
        return []
    if old_n == new_n:
        old_n = (old_text or "").strip()
        new_n = (new_text or "").strip()
        if old_n == new_n:
            return []
    sm = difflib.SequenceMatcher(None, old_n, new_n, autojunk=False)
    spans: list[dict[str, Any]] = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            continue
        spans.append(
            {
                "op": tag,
                "old": old_n[i1:i2],
                "new": new_n[j1:j2],
                "oldSpan": [i1, i2],
                "newSpan": [j1, j2],
            }
        )
    return spans


def font_key(name: str) -> str:
    base = (name or "").split("+")[-1]
    return re.sub(r"[\s\-]", "", base).lower()


def critical_tokens(value: str) -> dict[str, list[str]]:
    """金额、日期、长编号。从规范化文本提取，避免空白把同一个数拆开。"""
    text = normalize_text(value)
    return {
        "amounts": _AMOUNT.findall(text),
        "dates": _DATE.findall(text),
        "ids": _LONG_ID.findall(text),
    }


def tokens_differ(left: str, right: str) -> bool:
    return critical_tokens(left) != critical_tokens(right)


def looks_business(value: str) -> bool:
    return bool(_BUSINESS.search(value or ""))
