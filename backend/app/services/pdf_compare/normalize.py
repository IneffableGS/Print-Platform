from __future__ import annotations

import re
import unicodedata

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

_AMOUNT = re.compile(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+\.\d+")
_DATE = re.compile(r"\d{4}[-/.年]\d{1,2}[-/.月]\d{1,2}日?")
_LONG_ID = re.compile(r"(?<!\d)\d{6,}(?:[Xx])?(?!\d)")
_BUSINESS = re.compile(r"保单|合同|投保|被保险|受益|保险费|保费|现金价值|证件|姓名|保险金额|保额")


def normalize_text(value: str) -> str:
    text = unicodedata.normalize("NFKC", value or "")
    text = text.translate(_PUNCT)
    text = text.replace("\u00a0", " ").replace("\u200b", "")
    text = re.sub(r"\s+", "", text)
    return text.strip()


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
