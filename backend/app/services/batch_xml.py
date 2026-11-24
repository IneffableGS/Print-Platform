from __future__ import annotations

import re
import xml.etree.ElementTree as ET


_CONT_NO_RE = re.compile(r"<ContNo>\s*([^<]+?)\s*</ContNo>", re.IGNORECASE)


def extract_cont_no(xml_bytes: bytes) -> str:
    text = xml_bytes.decode("utf-8", errors="ignore")
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        match = _CONT_NO_RE.search(text)
        return (match.group(1).strip() if match else "")

    for node in root.iter():
        tag = node.tag.split("}")[-1] if isinstance(node.tag, str) else ""
        if tag.lower() == "contno" and (node.text or "").strip():
            return node.text.strip()
    match = _CONT_NO_RE.search(text)
    return match.group(1).strip() if match else ""
