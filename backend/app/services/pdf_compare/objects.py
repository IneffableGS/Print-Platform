"""P0-5 语义级 PDF 内部对象、页面五盒、字体 CMap 及数字/国密签章全检（零页面渲染）。"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import re
from typing import Any
import xml.etree.ElementTree as ET

import pymupdf

from app.services.pdf_compare.normalize import normalize_text
from app.services.pdf_compare.text_diff import _make

_SUBSET_FONT_RE = re.compile(r"^[A-Z]{6}\+")
_BYTERANGE_RE = re.compile(r"/ByteRange\s*\[\s*(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s*\]")
_CONTENTS_HEX_RE = re.compile(r"/Contents\s*<([0-9A-Fa-f\s]*)>")

# 标准与国密 OID 定义
_SM_OID_PREFIX = "1.2.156.10197"
_DIGEST_OIDS: dict[str, str] = {
    "1.3.14.3.2.26": "sha1",
    "2.16.840.1.101.3.4.2.1": "sha256",
    "2.16.840.1.101.3.4.2.2": "sha384",
    "2.16.840.1.101.3.4.2.3": "sha512",
    "1.2.156.10197.1.401": "sm3",
}
_OID_MESSAGE_DIGEST = "1.2.840.113549.1.9.4"
_OID_SIGNED_DATA = "1.2.840.113549.1.7.2"
_OID_RSA_SET = {
    "1.2.840.113549.1.1.1",
    "1.2.840.113549.1.1.5",
    "1.2.840.113549.1.1.11",
    "1.2.840.113549.1.1.12",
    "1.2.840.113549.1.1.13",
}
_OID_ECDSA_SET = {
    "1.2.840.10045.4.1",
    "1.2.840.10045.4.3.2",
    "1.2.840.10045.4.3.3",
    "1.2.840.10045.4.3.4",
}

_BOX_NAMES = ("mediabox", "cropbox", "trimbox", "bleedbox", "artbox")
_META_KEYS = ("title", "author", "subject", "keywords", "creator", "producer")
_XMP_SEMANTIC_TAGS = {
    "title": "xmp:title",
    "creator": "xmp:creator",
    "description": "xmp:description",
    "subject": "xmp:subject",
    "Keywords": "pdf:Keywords",
    "Producer": "pdf:Producer",
    "CreatorTool": "xmp:CreatorTool",
}


# ---------------------------------------------------------------------------
# 轻量 ASN.1 DER TLV 解析器与 CMS/国密签章校验
# ---------------------------------------------------------------------------
def _read_der_len(buf: bytes, pos: int) -> tuple[int, int]:
    if pos >= len(buf):
        raise ValueError("DER truncated length")
    first = buf[pos]
    pos += 1
    if first < 0x80:
        return first, pos
    n_bytes = first & 0x7F
    if n_bytes == 0 or pos + n_bytes > len(buf):
        raise ValueError("Unsupported indefinite or truncated DER length")
    val = int.from_bytes(buf[pos : pos + n_bytes], "big")
    return val, pos + n_bytes


def _parse_der_node(buf: bytes, pos: int = 0) -> tuple[int, bytes, int, int]:
    """返回 (tag, value_bytes, node_start, next_pos)。"""
    if pos >= len(buf):
        raise ValueError("DER EOF")
    tag = buf[pos]
    cur = pos + 1
    if (tag & 0x1F) == 0x1F:
        while cur < len(buf) and (buf[cur] & 0x80):
            cur += 1
        cur += 1
    length, val_start = _read_der_len(buf, cur)
    val_end = val_start + length
    if val_end > len(buf):
        raise ValueError("DER value out of bounds")
    return tag, buf[val_start:val_end], pos, val_end


def _parse_der_children(buf: bytes) -> list[tuple[int, bytes, int, int]]:
    items: list[tuple[int, bytes, int, int]] = []
    pos = 0
    while pos < len(buf):
        node = _parse_der_node(buf, pos)
        items.append(node)
        pos = node[3]
    return items


def _decode_oid(raw: bytes) -> str:
    if not raw:
        return ""
    first = raw[0]
    parts = [first // 40, first % 40]
    val = 0
    for b in raw[1:]:
        val = (val << 7) | (b & 0x7F)
        if not (b & 0x80):
            parts.append(val)
            val = 0
    return ".".join(str(p) for p in parts)


def _scan_der_oids(buf: bytes, out: list[str] | None = None) -> list[str]:
    if out is None:
        out = []
    pos = 0
    while pos < len(buf):
        try:
            tag, val, _s, nxt = _parse_der_node(buf, pos)
        except Exception:
            break
        if tag == 0x06:
            oid = _decode_oid(val)
            if oid and oid not in out:
                out.append(oid)
        elif tag & 0x20:
            _scan_der_oids(val, out)
        pos = nxt
    return out


def _scan_der_readable_strings(buf: bytes, out: list[str] | None = None) -> list[str]:
    if out is None:
        out = []
    pos = 0
    while pos < len(buf):
        try:
            tag, val, _s, nxt = _parse_der_node(buf, pos)
        except Exception:
            break
        if tag in {0x0C, 0x13, 0x16, 0x1A}:  # UTF8 / Printable / IA5 / Visible
            try:
                text = val.decode("utf-8", errors="ignore").strip()
                if len(text) >= 2 and text not in out:
                    out.append(text)
            except Exception:
                pass
        elif tag == 0x1E:  # BMPString
            try:
                text = val.decode("utf-16-be", errors="ignore").strip()
                if len(text) >= 2 and text not in out:
                    out.append(text)
            except Exception:
                pass
        elif tag & 0x20:
            _scan_der_readable_strings(val, out)
        pos = nxt
    return out


def _extract_der_signed_data(der_bytes: bytes) -> dict[str, Any]:
    """解析 CMS SignedData 顶层结构，提取 certificates DER 与 signerInfos。"""
    result: dict[str, Any] = {
        "valid_der": False,
        "trimmed_len": 0,
        "oids": [],
        "certs_der": [],
        "signer_infos": [],
    }
    try:
        tag, root_val, s, nxt = _parse_der_node(der_bytes, 0)
    except Exception:
        return result
    if tag != 0x30:
        return result
    trimmed = der_bytes[s:nxt]
    result["valid_der"] = True
    result["trimmed_len"] = len(trimmed)
    result["oids"] = _scan_der_oids(trimmed)

    try:
        top_children = _parse_der_children(root_val)
        if not top_children or top_children[0][0] != 0x06 or _decode_oid(top_children[0][1]) != _OID_SIGNED_DATA:
            return result
        sd_wrapper = next((c for c in top_children[1:] if c[0] == 0xA0), None)
        if not sd_wrapper:
            return result
        sd_tag, sd_val, _, _ = _parse_der_node(sd_wrapper[1], 0)
        if sd_tag != 0x30:
            return result
        sd_children = _parse_der_children(sd_val)
        for child in sd_children:
            if child[0] == 0xA0:
                # IMPLICIT SET OF CertificateChoices
                for cnode in _parse_der_children(child[1]):
                    cs, cn = cnode[2], cnode[3]
                    result["certs_der"].append(child[1][cs:cn])
        # 最后一个 SET (tag 0x31) 通常为 signerInfos
        signer_set = None
        for child in reversed(sd_children):
            if child[0] == 0x31:
                signer_set = child[1]
                break
        if signer_set is not None:
            for si_node in _parse_der_children(signer_set):
                if si_node[0] != 0x30:
                    continue
                si_parts = _parse_der_children(si_node[1])
                if len(si_parts) < 5:
                    continue
                # SignerInfo: version, sid, digestAlgorithm, [0 signedAttrs], signatureAlgorithm, signatureValue
                idx = 2
                dig_oid = ""
                if idx < len(si_parts) and si_parts[idx][0] == 0x30:
                    alg_children = _parse_der_children(si_parts[idx][1])
                    if alg_children and alg_children[0][0] == 0x06:
                        dig_oid = _decode_oid(alg_children[0][1])
                    idx += 1
                signed_attrs_raw = b""
                signed_attrs_md: bytes | None = None
                if idx < len(si_parts) and si_parts[idx][0] == 0xA0:
                    # 验证签章时，IMPLICIT [0] tag 须还原为 EXPLICIT SET OF tag 0x31
                    raw_attr_val = si_parts[idx][1]
                    signed_attrs_raw = _encode_der_tlv(0x31, raw_attr_val)
                    for attr in _parse_der_children(raw_attr_val):
                        if attr[0] != 0x30:
                            continue
                        a_parts = _parse_der_children(attr[1])
                        if len(a_parts) >= 2 and a_parts[0][0] == 0x06 and _decode_oid(a_parts[0][1]) == _OID_MESSAGE_DIGEST:
                            val_set = _parse_der_children(a_parts[1][1])
                            if val_set and val_set[0][0] == 0x04:
                                signed_attrs_md = val_set[0][1]
                    idx += 1
                sig_alg_oid = ""
                if idx < len(si_parts) and si_parts[idx][0] == 0x30:
                    alg_children = _parse_der_children(si_parts[idx][1])
                    if alg_children and alg_children[0][0] == 0x06:
                        sig_alg_oid = _decode_oid(alg_children[0][1])
                    idx += 1
                sig_val = b""
                if idx < len(si_parts) and si_parts[idx][0] == 0x04:
                    sig_val = si_parts[idx][1]
                result["signer_infos"].append(
                    {
                        "digestOid": dig_oid,
                        "digestAlg": _DIGEST_OIDS.get(dig_oid, dig_oid),
                        "signedAttrsForVerify": signed_attrs_raw,
                        "messageDigest": signed_attrs_md,
                        "signatureAlgOid": sig_alg_oid,
                        "signatureValue": sig_val,
                    }
                )
    except Exception:
        pass
    return result


def _encode_der_tlv(tag: int, content: bytes) -> bytes:
    n = len(content)
    if n < 0x80:
        lbytes = bytes([n])
    else:
        raw = n.to_bytes((n.bit_length() + 7) // 8, "big")
        lbytes = bytes([0x80 | len(raw)]) + raw
    return bytes([tag]) + lbytes + content


def _hash_bytes(alg_name: str, data: bytes) -> bytes | None:
    if alg_name == "sha256":
        return hashlib.sha256(data).digest()
    if alg_name == "sha384":
        return hashlib.sha384(data).digest()
    if alg_name == "sha512":
        return hashlib.sha512(data).digest()
    if alg_name == "sha1":
        return hashlib.sha1(data).digest()
    return None


def _crypto_hash_obj(alg_name: str) -> Any:
    from cryptography.hazmat.primitives import hashes

    return {
        "sha256": hashes.SHA256(),
        "sha384": hashes.SHA384(),
        "sha512": hashes.SHA512(),
        "sha1": hashes.SHA1(),
    }.get(alg_name)


def _inspect_single_signature(
    pdf_bytes: bytes,
    sig_obj_str: str,
    *,
    rect: list[float] | None,
    page_no: int | None,
    field_name: str,
    xref: int,
) -> dict[str, Any]:
    """对单条数字签章（含标准 CMS 与国密 SM2/SM3）执行 ByteRange 完整性 + 分层密码学校验。"""
    def _str_val(key: str) -> str:
        m = re.search(rf"/{key}\s*\(([^)]*)\)", sig_obj_str)
        if m:
            return m.group(1).strip()
        m_name = re.search(rf"/{key}\s*/([^\s/<>\[\]]+)", sig_obj_str)
        return m_name.group(1).strip() if m_name else ""

    subfilter = _str_val("SubFilter")
    filt = _str_val("Filter")
    sign_time = _str_val("M")
    reason = _str_val("Reason")
    location = _str_val("Location")

    br_match = _BYTERANGE_RE.search(sig_obj_str)
    byte_range: list[int] | None = None
    if br_match:
        byte_range = [int(br_match.group(k)) for k in range(1, 5)]

    hex_match = _CONTENTS_HEX_RE.search(sig_obj_str)
    der_raw = b""
    if hex_match:
        cleaned_hex = re.sub(r"\s+", "", hex_match.group(1))
        if len(cleaned_hex) >= 4:
            try:
                der_raw = bytes.fromhex(cleaned_hex if len(cleaned_hex) % 2 == 0 else cleaned_hex[:-1])
            except Exception:
                der_raw = b""

    parsed = _extract_der_signed_data(der_raw) if der_raw else {"valid_der": False, "oids": [], "certs_der": [], "signer_infos": []}
    oids = parsed.get("oids") or []
    is_gm = bool(
        "bjca" in subfilter.lower()
        or "bjca" in filt.lower()
        or "sm2" in subfilter.lower()
        or any(str(oid).startswith(_SM_OID_PREFIX) for oid in oids)
    )

    # 校验 ByteRange 结构合法性与覆盖边界
    file_len = len(pdf_bytes)
    byte_range_ok = False
    end_offset = 0
    if byte_range and len(byte_range) == 4:
        off1, len1, off2, len2 = byte_range
        end_offset = off2 + len2
        if (
            off1 == 0
            and len1 > 0
            and off2 > off1 + len1
            and len2 > 0
            and end_offset <= file_len
        ):
            gap = pdf_bytes[off1 + len1 : off2].strip()
            if gap.startswith(b"<") and gap.endswith(b">"):
                byte_range_ok = True

    # 提取证书元信息（X.509 优先，若 cryptography 暂不支持国密曲线 OID 则用 ASN.1 可读字段降级）
    subjects: list[str] = []
    cert_expired = False
    certs_loaded: list[Any] = []
    if parsed.get("certs_der"):
        try:
            from cryptography import x509

            now_utc = datetime.now(timezone.utc)
            for cder in parsed["certs_der"]:
                try:
                    cert = x509.load_der_x509_certificate(cder)
                    certs_loaded.append(cert)
                    subj = cert.subject.rfc4514_string()
                    if subj and subj not in subjects:
                        subjects.append(subj)
                    if now_utc < cert.not_valid_before_utc or now_utc > cert.not_valid_after_utc:
                        cert_expired = True
                except Exception:
                    strs = _scan_der_readable_strings(cder)
                    if strs:
                        subjects.append(" / ".join(strs[:4]))
        except Exception:
            pass
    if not subjects and der_raw:
        fallback_strs = _scan_der_readable_strings(der_raw[: parsed.get("trimmed_len") or len(der_raw)])
        if fallback_strs:
            subjects = [" / ".join(fallback_strs[:4])]

    # 密码学校验
    if not byte_range_ok:
        crypto_status = "BYTERANGE_TAMPERED"
    elif is_gm:
        crypto_status = "UNSUPPORTED_GM_ALGORITHM"
    elif not parsed.get("valid_der") or not parsed.get("signer_infos"):
        crypto_status = "MALFORMED_CMS"
    else:
        # 标准 CMS 验签（RSA / ECDSA + SHA-1/256/384/512）
        signed_data = pdf_bytes[byte_range[0] : byte_range[0] + byte_range[1]] + pdf_bytes[byte_range[2] : byte_range[2] + byte_range[3]]
        si = parsed["signer_infos"][0]
        alg = si.get("digestAlg") or ""
        actual_digest = _hash_bytes(alg, signed_data)
        expected_md = si.get("messageDigest")
        if actual_digest is None:
            crypto_status = f"UNSUPPORTED_DIGEST_{alg or 'UNKNOWN'}"
        elif expected_md is not None and actual_digest != expected_md:
            crypto_status = "CRYPTO_INVALID_DIGEST"
        else:
            # 用加载到的证书尝试验签
            from cryptography.hazmat.primitives.asymmetric import ec, padding as asym_padding, rsa

            h_obj = _crypto_hash_obj(alg)
            to_verify = si.get("signedAttrsForVerify") or signed_data
            sig_bytes = si.get("signatureValue") or b""
            verified_any = False
            tried_any = False
            for cert in certs_loaded:
                try:
                    pub = cert.public_key()
                    if isinstance(pub, rsa.RSAPublicKey) and h_obj is not None:
                        tried_any = True
                        pub.verify(sig_bytes, to_verify, asym_padding.PKCS1v15(), h_obj)
                        verified_any = True
                        break
                    if isinstance(pub, ec.EllipticCurvePublicKey) and h_obj is not None:
                        tried_any = True
                        pub.verify(sig_bytes, to_verify, ec.ECDSA(h_obj))
                        verified_any = True
                        break
                except Exception:
                    continue
            if verified_any:
                crypto_status = "CERT_EXPIRED" if cert_expired else "CRYPTO_VALID"
            elif tried_any:
                crypto_status = "CRYPTO_INVALID_SIGNATURE"
            else:
                crypto_status = "UNSUPPORTED_CMS_KEY"

    return {
        "xref": xref,
        "fieldName": field_name,
        "page": page_no,
        "rect": [round(float(v), 2) for v in rect] if rect else None,
        "filter": filt,
        "subFilter": subfilter,
        "signingTime": sign_time,
        "reason": reason,
        "location": location,
        "byteRange": byte_range,
        "endOffset": end_offset,
        "byteRangeValid": byte_range_ok,
        "isGm": is_gm,
        "oids": oids[:12],
        "subjects": subjects[:4],
        "certExpired": cert_expired,
        "cryptoStatus": crypto_status,
        "contentsSha256": hashlib.sha256(der_raw[: parsed.get("trimmed_len") or len(der_raw)]).hexdigest() if der_raw else "",
    }


def _collect_signatures(doc: pymupdf.Document, pdf_bytes: bytes) -> dict[str, Any]:
    """全量扫描 PDF 底层 xref，捕获所有 /Type /Sig 与 /FT /Sig（含无 AcroForm 的 BJCA 签章）。"""
    # 先建立页面 xref -> 1-based 页码映射，零页面渲染即可解析 /P 引用的页码
    page_xref_to_no: dict[int, int] = {}
    for p_idx in range(doc.page_count):
        try:
            page_xref_to_no[int(doc[p_idx].xref)] = p_idx + 1
        except Exception:
            continue

    sig_to_widget: dict[int, dict[str, Any]] = {}
    sig_val_xrefs: list[int] = []
    seen_val_xrefs: set[int] = set()

    for xr in range(1, doc.xref_length()):
        try:
            obj = doc.xref_object(xr, compressed=False)
        except Exception:
            continue
        if "/FT /Sig" in obj or "/FT/Sig" in obj:
            v_match = re.search(r"/V\s+(\d+)\s+\d+\s+R", obj)
            p_match = re.search(r"/P\s+(\d+)\s+\d+\s+R", obj)
            r_match = re.search(r"/Rect\s*\[\s*([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s*\]", obj)
            t_match = re.search(r"/T\s*\(([^)]*)\)", obj)
            p_no = page_xref_to_no.get(int(p_match.group(1))) if p_match else None
            rect = [float(r_match.group(k)) for k in range(1, 5)] if r_match else None
            fname = t_match.group(1) if t_match else ""
            if v_match:
                v_xr = int(v_match.group(1))
                sig_to_widget[v_xr] = {"page": p_no, "rect": rect, "fieldName": fname}
        if "/Type /Sig" in obj or "/Type/Sig" in obj:
            if xr not in seen_val_xrefs:
                seen_val_xrefs.add(xr)
                sig_val_xrefs.append(xr)

    signatures: list[dict[str, Any]] = []
    for v_xr in sig_val_xrefs:
        try:
            sig_obj = doc.xref_object(v_xr, compressed=False)
        except Exception:
            continue
        meta = sig_to_widget.get(v_xr, {})
        signatures.append(
            _inspect_single_signature(
                pdf_bytes,
                sig_obj,
                rect=meta.get("rect"),
                page_no=meta.get("page"),
                field_name=meta.get("fieldName") or f"Sig-{v_xr}",
                xref=v_xr,
            )
        )

    # 检测所有签章覆盖范围之后的未签名增量更新（防 %%EOF 后篡改）
    post_sig_modified = False
    if signatures:
        valid_ends = [int(s["endOffset"]) for s in signatures if s.get("byteRangeValid")]
        if valid_ends:
            latest_end = max(valid_ends)
            trailing = pdf_bytes[latest_end:].strip()
            if trailing:
                post_sig_modified = True
                for s in signatures:
                    if int(s.get("endOffset") or 0) == latest_end:
                        s["postSigModified"] = True

    return {
        "count": len(signatures),
        "postSigModified": post_sig_modified,
        "signatures": signatures,
    }


# ---------------------------------------------------------------------------
# 语义级 PDF 对象快照提取（AcroForm / Links / Annots / Attachments / OCG / Metadata / Boxes）
# ---------------------------------------------------------------------------
def _norm_font_name(name: str) -> str:
    return _SUBSET_FONT_RE.sub("", str(name or "").strip())


def _rect_list(rect: Any) -> list[float] | None:
    if not rect:
        return None
    try:
        return [round(float(rect.x0), 1), round(float(rect.y0), 1), round(float(rect.x1), 1), round(float(rect.y1), 1)]
    except Exception:
        return None


def _extract_semantic_metadata(doc: pymupdf.Document) -> dict[str, str]:
    raw_meta = doc.metadata or {}
    out: dict[str, str] = {}
    for k in _META_KEYS:
        val = str(raw_meta.get(k) or "").strip()
        if val:
            out[k] = _norm_font_name(val)
    try:
        xmp = doc.get_xml_metadata() or ""
    except Exception:
        xmp = ""
    if xmp:
        try:
            root = ET.fromstring(xmp)
            for elem in root.iter():
                local = elem.tag.split("}")[-1]
                if local in _XMP_SEMANTIC_TAGS:
                    txt = "".join(elem.itertext()).strip()
                    if txt:
                        out.setdefault(_XMP_SEMANTIC_TAGS[local], txt[:300])
        except Exception:
            pass
    return out


def _extract_attachments(doc: pymupdf.Document) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    try:
        names = list(doc.embfile_names() or [])
    except Exception:
        names = []
    for name in names:
        try:
            raw = doc.embfile_get(name) or b""
            digest = hashlib.sha256(raw).hexdigest()
            size = len(raw)
        except Exception:
            digest = ""
            size = -1
        out[str(name)] = {"name": str(name), "sha256": digest, "size": size}
    return out


def _extract_ocgs(doc: pymupdf.Document) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    try:
        ocgs = doc.get_ocgs() or {}
    except Exception:
        ocgs = {}
    ui_by_xref: dict[int, dict[str, Any]] = {}
    try:
        for cfg in doc.layer_ui_configs() or []:
            xr = int(cfg.get("xref") or cfg.get("number") or 0)
            if xr:
                ui_by_xref[xr] = cfg
    except Exception:
        pass
    for xr, info in ocgs.items():
        name = str((info or {}).get("name") or f"ocg-{xr}").strip()
        cfg = ui_by_xref.get(int(xr), {})
        # 采集 /Usage /Print 状态
        print_state = ""
        try:
            raw_obj = doc.xref_object(int(xr), compressed=False)
            m_pr = re.search(r"/PrintState\s*/([A-Za-z]+)", raw_obj)
            if m_pr:
                print_state = m_pr.group(1)
        except Exception:
            pass
        out[name] = {
            "name": name,
            "on": bool((info or {}).get("on", True)),
            "intent": str((info or {}).get("intent") or ""),
            "printState": print_state or str(cfg.get("on", "")),
        }
    return out


def _extract_page_objects(page: pymupdf.Page, page_no: int) -> dict[str, Any]:
    # 1. AcroForm Widgets
    widgets: list[dict[str, Any]] = []
    try:
        for idx, w in enumerate(page.widgets() or []):
            fname = str(getattr(w, "field_name", "") or f"field_{idx}").strip()
            fval = str(getattr(w, "field_value", "") or "")
            ftype = str(getattr(w, "field_type_string", "") or getattr(w, "field_type", "") or "")
            flags = int(getattr(w, "field_flags", 0) or 0)
            widgets.append(
                {
                    "name": fname,
                    "value": fval,
                    "type": ftype,
                    "flags": flags,
                    "bbox": _rect_list(getattr(w, "rect", None)),
                }
            )
    except Exception:
        pass

    # 2. Links
    links: list[dict[str, Any]] = []
    try:
        for lk in page.get_links() or []:
            uri = str(lk.get("uri") or "").strip()
            dest_page = lk.get("page")
            kind = int(lk.get("kind") or 0)
            if not uri and dest_page is None:
                continue
            links.append(
                {
                    "kind": kind,
                    "uri": uri,
                    "destPage": int(dest_page) + 1 if isinstance(dest_page, int) and dest_page >= 0 else None,
                    "bbox": _rect_list(lk.get("from")),
                }
            )
    except Exception:
        pass

    # 3. Annotations（排除 Link 与 Widget/Sig，保留常规批注、高亮、图章注释等）
    annots: list[dict[str, Any]] = []
    try:
        for an in page.annots() or []:
            atype = getattr(an, "type", None) or (0, "")
            subtype = str(atype[1] if isinstance(atype, (tuple, list)) and len(atype) > 1 else atype or "")
            if subtype in {"Link", "Widget"}:
                continue
            info = getattr(an, "info", None) or {}
            content = str(info.get("content") or "").strip()
            title = str(info.get("title") or "").strip()
            subj = str(info.get("subject") or "").strip()
            annots.append(
                {
                    "subtype": subtype,
                    "content": content,
                    "title": title,
                    "subject": subj,
                    "flags": int(getattr(an, "flags", 0) or 0),
                    "bbox": _rect_list(getattr(an, "rect", None)),
                }
            )
    except Exception:
        pass

    # 4. 五盒页面几何
    boxes: dict[str, list[float] | None] = {}
    for bname in _BOX_NAMES:
        try:
            r = getattr(page, bname, None)
            boxes[bname] = [round(float(r.x0), 2), round(float(r.y0), 2), round(float(r.x1), 2), round(float(r.y1), 2)] if r else None
        except Exception:
            boxes[bname] = None

    return {
        "page": page_no,
        "width": round(float(page.rect.width), 2),
        "height": round(float(page.rect.height), 2),
        "widgets": widgets,
        "links": links,
        "annots": annots,
        "boxes": boxes,
    }


def _page_size(page: dict[str, Any] | None) -> tuple[float, float] | None:
    if not page:
        return None
    return (float(page.get("width") or 0.0), float(page.get("height") or 0.0))


def _obj_diff(
    kind: str,
    method: str,
    risk: str,
    needs_review: bool,
    old_page: int | None,
    new_page: int | None,
    old_text: str,
    new_text: str,
    old_bbox: list[float] | None,
    new_bbox: list[float] | None,
    old_size: tuple[float, float] | None,
    new_size: tuple[float, float] | None,
    evidence: dict[str, Any],
    *,
    diff_type: str = "pdf_object",
) -> dict[str, Any]:
    return _make(
        diff_type,
        risk,
        0.94 if risk == "high" else 0.88,
        needs_review,
        old_page,
        new_page,
        old_text,
        new_text,
        old_bbox,
        new_bbox,
        old_size,
        new_size,
        method,
        {"kind": kind, **evidence},
    )


def _compare_pair_widgets(
    old_pobj: dict[str, Any],
    new_pobj: dict[str, Any],
    op_no: int,
    np_no: int,
    old_sz: tuple[float, float] | None,
    new_sz: tuple[float, float] | None,
) -> list[dict[str, Any]]:
    diffs: list[dict[str, Any]] = []
    lw = {w["name"]: w for w in old_pobj["widgets"]}
    rw = {w["name"]: w for w in new_pobj["widgets"]}
    for name in sorted(set(lw) | set(rw)):
        l_item = lw.get(name)
        r_item = rw.get(name)
        if l_item and not r_item:
            diffs.append(
                _obj_diff(
                    "acroform_field",
                    "pymupdf-object-acroform",
                    "high",
                    True,
                    op_no,
                    None,
                    f"{name}={l_item['value']}",
                    "",
                    l_item["bbox"],
                    None,
                    old_sz,
                    None,
                    {"change": "deleted", "fieldName": name, "oldValue": l_item["value"]},
                )
            )
        elif r_item and not l_item:
            diffs.append(
                _obj_diff(
                    "acroform_field",
                    "pymupdf-object-acroform",
                    "high",
                    True,
                    None,
                    np_no,
                    "",
                    f"{name}={r_item['value']}",
                    None,
                    r_item["bbox"],
                    None,
                    new_sz,
                    {"change": "added", "fieldName": name, "newValue": r_item["value"]},
                )
            )
        elif l_item and r_item:
            if l_item["value"] != r_item["value"] or l_item["flags"] != r_item["flags"] or l_item["type"] != r_item["type"]:
                diffs.append(
                    _obj_diff(
                        "acroform_field",
                        "pymupdf-object-acroform",
                        "high",
                        True,
                        op_no,
                        np_no,
                        f"{name}={l_item['value']}",
                        f"{name}={r_item['value']}",
                        l_item["bbox"],
                        r_item["bbox"],
                        old_sz,
                        new_sz,
                        {
                            "change": "modified",
                            "fieldName": name,
                            "oldValue": l_item["value"],
                            "newValue": r_item["value"],
                            "oldFlags": l_item["flags"],
                            "newFlags": r_item["flags"],
                        },
                    )
                )
    return diffs


def _compare_pair_links(
    old_pobj: dict[str, Any],
    new_pobj: dict[str, Any],
    op_no: int,
    np_no: int,
    old_sz: tuple[float, float] | None,
    new_sz: tuple[float, float] | None,
) -> list[dict[str, Any]]:
    diffs: list[dict[str, Any]] = []
    left = list(old_pobj["links"])
    right = list(new_pobj["links"])
    if not left and not right:
        return diffs

    def _sig(lk: dict[str, Any]) -> tuple[Any, ...]:
        return (lk["kind"], lk["uri"], lk["destPage"])

    # 先精确消去完全相同链接，再对同位置替换 URI 报高危篡改
    used_r: set[int] = set()
    unmatched_l: list[int] = []
    for li, l_item in enumerate(left):
        hit = next((ri for ri, r_item in enumerate(right) if ri not in used_r and _sig(l_item) == _sig(r_item)), None)
        if hit is not None:
            used_r.add(hit)
        else:
            unmatched_l.append(li)
    unmatched_r = [ri for ri in range(len(right)) if ri not in used_r]

    paired_r: set[int] = set()
    for li in unmatched_l:
        l_item = left[li]
        lb = l_item["bbox"]
        best_ri = None
        if lb:
            for ri in unmatched_r:
                if ri in paired_r or not right[ri]["bbox"]:
                    continue
                rb = right[ri]["bbox"]
                if abs(lb[0] - rb[0]) <= 24.0 and abs(lb[1] - rb[1]) <= 24.0:
                    best_ri = ri
                    break
        if best_ri is not None:
            paired_r.add(best_ri)
            r_item = right[best_ri]
            old_t = l_item["uri"] or f"page:{l_item['destPage']}"
            new_t = r_item["uri"] or f"page:{r_item['destPage']}"
            diffs.append(
                _obj_diff(
                    "hyperlink",
                    "pymupdf-object-link",
                    "high",
                    True,
                    op_no,
                    np_no,
                    old_t,
                    new_t,
                    lb,
                    r_item["bbox"],
                    old_sz,
                    new_sz,
                    {"change": "modified", "oldUri": l_item["uri"], "newUri": r_item["uri"]},
                )
            )
        else:
            old_t = l_item["uri"] or f"page:{l_item['destPage']}"
            diffs.append(
                _obj_diff(
                    "hyperlink",
                    "pymupdf-object-link",
                    "high",
                    True,
                    op_no,
                    None,
                    old_t,
                    "",
                    lb,
                    None,
                    old_sz,
                    None,
                    {"change": "deleted", "oldUri": l_item["uri"]},
                )
            )
    for ri in unmatched_r:
        if ri in paired_r:
            continue
        r_item = right[ri]
        new_t = r_item["uri"] or f"page:{r_item['destPage']}"
        diffs.append(
            _obj_diff(
                "hyperlink",
                "pymupdf-object-link",
                "high",
                True,
                None,
                np_no,
                "",
                new_t,
                None,
                r_item["bbox"],
                None,
                new_sz,
                {"change": "added", "newUri": r_item["uri"]},
            )
        )
    return diffs


def _compare_pair_annots(
    old_pobj: dict[str, Any],
    new_pobj: dict[str, Any],
    op_no: int,
    np_no: int,
    old_sz: tuple[float, float] | None,
    new_sz: tuple[float, float] | None,
) -> list[dict[str, Any]]:
    diffs: list[dict[str, Any]] = []
    left = list(old_pobj["annots"])
    right = list(new_pobj["annots"])
    if not left and not right:
        return diffs

    def _sig(an: dict[str, Any]) -> tuple[Any, ...]:
        return (an["subtype"], normalize_text(an["content"]), normalize_text(an["title"]), an["flags"])

    used_r: set[int] = set()
    for l_item in left:
        hit = next((ri for ri, r_item in enumerate(right) if ri not in used_r and _sig(l_item) == _sig(r_item)), None)
        if hit is not None:
            used_r.add(hit)
            continue
        desc = f"{l_item['subtype']}: {l_item['content'] or l_item['title']}".strip(": ")
        diffs.append(
            _obj_diff(
                "annotation",
                "pymupdf-object-annotation",
                "low",
                True,
                op_no,
                None,
                desc,
                "",
                l_item["bbox"],
                None,
                old_sz,
                None,
                {"change": "deleted", "subtype": l_item["subtype"], "content": l_item["content"], "pairedPage": np_no},
            )
        )
    for ri, r_item in enumerate(right):
        if ri in used_r:
            continue
        desc = f"{r_item['subtype']}: {r_item['content'] or r_item['title']}".strip(": ")
        diffs.append(
            _obj_diff(
                "annotation",
                "pymupdf-object-annotation",
                "low",
                True,
                None,
                np_no,
                "",
                desc,
                None,
                r_item["bbox"],
                None,
                new_sz,
                {"change": "added", "subtype": r_item["subtype"], "content": r_item["content"], "pairedPage": op_no},
            )
        )
    return diffs


def inspect_pdf_objects(
    old_bytes: bytes,
    new_bytes: bytes,
    old_doc_data: dict[str, Any],
    new_doc_data: dict[str, Any],
    pairs: list[dict[str, Any]],
    *,
    old_session: Any = None,
    new_session: Any = None,
    identical_bytes: bool = False,
) -> tuple[list[dict[str, Any]], str, str, dict[str, Any]]:
    """执行 P0-5 语义级 PDF 内部对象与数字/国密签章全检，不触发任何页面渲染。"""
    from app.services.pdf_compare.session import DocumentSession

    own_old = old_session is None
    own_new = new_session is None and not identical_bytes
    active_old = old_session or DocumentSession(old_bytes)
    active_new = active_old if identical_bytes else (new_session or DocumentSession(new_bytes))

    try:
        odoc = active_old.doc
        ndoc = active_new.doc
    except Exception:
        if own_old:
            active_old.close()
        if own_new:
            active_new.close()
        return [], "failed", "failed", {"error": "object_open_failed"}

    diffs: list[dict[str, Any]] = []
    integrity_issues = False
    try:
        old_sigs = _collect_signatures(odoc, old_bytes)
        new_sigs = old_sigs if identical_bytes else _collect_signatures(ndoc, new_bytes)

        # 单边签章自检完整性异常（ByteRange 越界、签后增量篡改、标准 CMS 验签失败）
        for side_label, sig_bundle, ref_bytes in (("old", old_sigs, old_bytes), ("new", new_sigs, new_bytes)):
            if sig_bundle.get("postSigModified"):
                integrity_issues = True
                sig0 = sig_bundle["signatures"][0] if sig_bundle["signatures"] else {}
                diffs.append(
                    _obj_diff(
                        "digital_signature",
                        "pymupdf-object-signature",
                        "high",
                        True,
                        sig0.get("page") if side_label == "old" else None,
                        sig0.get("page") if side_label == "new" else None,
                        "已签署范围完整" if side_label == "old" else "",
                        f"{side_label} 文档在最后签章后存在未签名增量修改 (len={len(ref_bytes)})",
                        sig0.get("rect") if side_label == "old" else None,
                        sig0.get("rect") if side_label == "new" else None,
                        None,
                        None,
                        {"change": "post_sig_modified", "side": side_label, "cryptoStatus": "POST_SIG_MODIFIED"},
                    )
                )
            for s in sig_bundle.get("signatures") or []:
                st = str(s.get("cryptoStatus") or "")
                if st in {"BYTERANGE_TAMPERED", "CRYPTO_INVALID_DIGEST", "CRYPTO_INVALID_SIGNATURE", "MALFORMED_CMS"}:
                    integrity_issues = True
                    diffs.append(
                        _obj_diff(
                            "digital_signature",
                            "pymupdf-object-signature",
                            "high",
                            True,
                            s.get("page") if side_label == "old" else None,
                            s.get("page") if side_label == "new" else None,
                            "",
                            f"{side_label} 签章完整性/验签异常：{st} ({s.get('subFilter') or s.get('fieldName')})",
                            s.get("rect") if side_label == "old" else None,
                            s.get("rect") if side_label == "new" else None,
                            None,
                            None,
                            {"change": "signature_invalid", "side": side_label, "cryptoStatus": st, "subFilter": s.get("subFilter")},
                        )
                    )

        if identical_bytes:
            # 同字节文档不重复对比双侧对象，直接输出对象盘点与真实完整性状态
            summary = {
                "signatures": {"old": old_sigs, "new": old_sigs},
                "attachments": {"oldCount": len(_extract_attachments(odoc)), "newCount": len(_extract_attachments(odoc))},
                "ocgs": {"oldCount": len(_extract_ocgs(odoc)), "newCount": len(_extract_ocgs(odoc))},
                "identicalBytes": True,
            }
            if integrity_issues:
                integrity_state = "failed"
            elif old_sigs["count"] == 0:
                integrity_state = "not_present"
            elif any(s.get("isGm") for s in old_sigs.get("signatures") or []):
                integrity_state = "partial_gm"
            else:
                integrity_state = "verified"
            return diffs, "verified", integrity_state, summary

        # 非同字节：双版签章存在性/数量/签署方/摘要内容对比
        if old_sigs["count"] != new_sigs["count"]:
            o_cnt, n_cnt = old_sigs["count"], new_sigs["count"]
            diffs.append(
                _obj_diff(
                    "digital_signature",
                    "pymupdf-object-signature",
                    "high",
                    True,
                    old_sigs["signatures"][0].get("page") if o_cnt else None,
                    new_sigs["signatures"][0].get("page") if n_cnt else None,
                    f"电子签章 {o_cnt} 个",
                    f"电子签章 {n_cnt} 个",
                    None,
                    None,
                    None,
                    None,
                    {"change": "signature_count_changed", "oldCount": o_cnt, "newCount": n_cnt},
                )
            )
        elif old_sigs["count"] > 0:
            # 比较签署主体与 SubFilter；注意同一批模板在重签批次中 SigningTime/Contents 可能不同，仅当签署主体或 SubFilter 变更时标为差异
            o_subjs = sorted({sub for s in old_sigs["signatures"] for sub in s.get("subjects") or []})
            n_subjs = sorted({sub for s in new_sigs["signatures"] for sub in s.get("subjects") or []})
            o_sfs = sorted({s.get("subFilter") or "" for s in old_sigs["signatures"]})
            n_sfs = sorted({s.get("subFilter") or "" for s in new_sigs["signatures"]})
            if o_subjs != n_subjs or o_sfs != n_sfs:
                diffs.append(
                    _obj_diff(
                        "digital_signature",
                        "pymupdf-object-signature",
                        "high",
                        True,
                        old_sigs["signatures"][0].get("page"),
                        new_sigs["signatures"][0].get("page"),
                        f"签章主体 {'; '.join(o_subjs) or o_sfs}",
                        f"签章主体 {'; '.join(n_subjs) or n_sfs}",
                        None,
                        None,
                        None,
                        None,
                        {"change": "signer_changed", "oldSubjects": o_subjs, "newSubjects": n_subjs, "oldSubFilters": o_sfs, "newSubFilters": n_sfs},
                    )
                )

        # 文档级：Attachments（嵌入附件）
        old_att = _extract_attachments(odoc)
        new_att = _extract_attachments(ndoc)
        for name in sorted(set(old_att) | set(new_att)):
            la, ra = old_att.get(name), new_att.get(name)
            if la and not ra:
                diffs.append(
                    _obj_diff(
                        "attachment",
                        "pymupdf-object-attachment",
                        "high",
                        True,
                        None,
                        None,
                        f"{name} ({la['sha256'][:12]})",
                        "",
                        None,
                        None,
                        None,
                        None,
                        {"change": "deleted", "attachmentName": name, "oldSha256": la["sha256"]},
                    )
                )
            elif ra and not la:
                diffs.append(
                    _obj_diff(
                        "attachment",
                        "pymupdf-object-attachment",
                        "high",
                        True,
                        None,
                        None,
                        "",
                        f"{name} ({ra['sha256'][:12]})",
                        None,
                        None,
                        None,
                        None,
                        {"change": "added", "attachmentName": name, "newSha256": ra["sha256"]},
                    )
                )
            elif la and ra and la["sha256"] != ra["sha256"]:
                diffs.append(
                    _obj_diff(
                        "attachment",
                        "pymupdf-object-attachment",
                        "high",
                        True,
                        None,
                        None,
                        f"{name} ({la['sha256'][:12]}, {la['size']}B)",
                        f"{name} ({ra['sha256'][:12]}, {ra['size']}B)",
                        None,
                        None,
                        None,
                        None,
                        {"change": "modified", "attachmentName": name, "oldSha256": la["sha256"], "newSha256": ra["sha256"]},
                    )
                )

        # 文档级：OCGs 可选图层
        old_ocg = _extract_ocgs(odoc)
        new_ocg = _extract_ocgs(ndoc)
        for name in sorted(set(old_ocg) | set(new_ocg)):
            lo, ro = old_ocg.get(name), new_ocg.get(name)
            if lo != ro:
                diffs.append(
                    _obj_diff(
                        "ocg_layer",
                        "pymupdf-object-ocg",
                        "high",
                        True,
                        None,
                        None,
                        str(lo or "absent"),
                        str(ro or "absent"),
                        None,
                        None,
                        None,
                        None,
                        {"layerName": name, "oldLayer": lo, "newLayer": ro},
                    )
                )

        # 文档级：语义 Metadata & XMP
        old_meta = _extract_semantic_metadata(odoc)
        new_meta = _extract_semantic_metadata(ndoc)
        changed_meta = {
            k: (old_meta.get(k, ""), new_meta.get(k, ""))
            for k in sorted(set(old_meta) | set(new_meta))
            if old_meta.get(k, "") != new_meta.get(k, "")
        }
        if changed_meta:
            diffs.append(
                _obj_diff(
                    "metadata",
                    "pymupdf-object-metadata",
                    "low",
                    True,
                    None,
                    None,
                    "; ".join(f"{k}={v[0]}" for k, v in changed_meta.items() if v[0])[:400],
                    "; ".join(f"{k}={v[1]}" for k, v in changed_meta.items() if v[1])[:400],
                    None,
                    None,
                    None,
                    None,
                    {"changedKeys": list(changed_meta.keys()), "changes": changed_meta},
                )
            )

        # 页级对象：AcroForm / Links / Annotations / 五盒页面几何 / 字体编码 CMap 差异
        old_pages_map = {int(p["pageNumber"]): p for p in (old_doc_data.get("pages") or [])}
        new_pages_map = {int(p["pageNumber"]): p for p in (new_doc_data.get("pages") or [])}
        old_pobj_cache: dict[int, dict[str, Any]] = {}
        new_pobj_cache: dict[int, dict[str, Any]] = {}

        def _get_old_pobj(pno: int) -> dict[str, Any]:
            if pno not in old_pobj_cache:
                old_pobj_cache[pno] = _extract_page_objects(odoc[pno - 1], pno)
            return old_pobj_cache[pno]

        def _get_new_pobj(pno: int) -> dict[str, Any]:
            if pno not in new_pobj_cache:
                new_pobj_cache[pno] = _extract_page_objects(ndoc[pno - 1], pno)
            return new_pobj_cache[pno]

        skipped_pages: list[dict[str, Any]] = []
        seen_skipped: set[tuple[str, int]] = set()
        confident_pair_count = 0

        for pair in pairs:
            rel = str(pair.get("relation") or "uncertain")
            conf = bool(pair.get("confident"))
            if rel != "one_to_one" or not conf:
                if rel in {"split_candidate", "merge_candidate", "uncertain", "unreadable"} or (rel == "one_to_one" and not conf):
                    is_blk = rel in {"uncertain", "unreadable"} or (rel == "one_to_one" and not conf)
                    for pno in pair.get("oldPages") or ([pair["oldPage"]] if pair.get("oldPage") is not None else []):
                        key = ("old", int(pno))
                        if key not in seen_skipped:
                            seen_skipped.add(key)
                            skipped_pages.append(
                                {
                                    "side": "old",
                                    "page": int(pno),
                                    "module": "objects",
                                    "reason": f"page_objects_skipped_on_{rel}",
                                    "blocking": is_blk,
                                }
                            )
                    for pno in pair.get("newPages") or ([pair["newPage"]] if pair.get("newPage") is not None else []):
                        key = ("new", int(pno))
                        if key not in seen_skipped:
                            seen_skipped.add(key)
                            skipped_pages.append(
                                {
                                    "side": "new",
                                    "page": int(pno),
                                    "module": "objects",
                                    "reason": f"page_objects_skipped_on_{rel}",
                                    "blocking": is_blk,
                                }
                            )
                continue
            confident_pair_count += 1
            op_no = int(pair["oldPage"])
            np_no = int(pair["newPage"])
            op_obj = _get_old_pobj(op_no)
            np_obj = _get_new_pobj(np_no)
            op_data = old_pages_map.get(op_no)
            np_data = new_pages_map.get(np_no)
            old_sz = _page_size(op_data) or (op_obj["width"], op_obj["height"])
            new_sz = _page_size(np_data) or (np_obj["width"], np_obj["height"])

            diffs.extend(_compare_pair_widgets(op_obj, np_obj, op_no, np_no, old_sz, new_sz))
            diffs.extend(_compare_pair_links(op_obj, np_obj, op_no, np_no, old_sz, new_sz))
            diffs.extend(_compare_pair_annots(op_obj, np_obj, op_no, np_no, old_sz, new_sz))

            # 五盒页面几何对比（忽略常规 A4<->Letter 等比/标准纸型转换抖动；严格检出方向翻转、剧烈尺寸畸变或相对 MediaBox 的裁剪/裁切/出血框异动）
            box_changes: dict[str, tuple[list[float] | None, list[float] | None]] = {}
            l_mb = op_obj["boxes"].get("mediabox")
            r_mb = np_obj["boxes"].get("mediabox")
            if l_mb and r_mb:
                lw = max(1.0, float(l_mb[2]) - float(l_mb[0]))
                lh = max(1.0, float(l_mb[3]) - float(l_mb[1]))
                rw = max(1.0, float(r_mb[2]) - float(r_mb[0]))
                rh = max(1.0, float(r_mb[3]) - float(r_mb[1]))
                flip = (lw > lh) != (rw > rh)
                scale_diff = max(lw / rw, rw / lw, lh / rh, rh / lh) > 1.20
                ar_diff = abs((lw / lh) / (rw / rh) - 1.0) > 0.15
                if flip or scale_diff or ar_diff:
                    box_changes["mediabox"] = (l_mb, r_mb)
                for bname in ("cropbox", "trimbox", "bleedbox", "artbox"):
                    lb = op_obj["boxes"].get(bname)
                    rb = np_obj["boxes"].get(bname)
                    if lb and rb:
                        nl = [(lb[0] - l_mb[0]) / lw, (lb[1] - l_mb[1]) / lh, (lb[2] - l_mb[0]) / lw, (lb[3] - l_mb[1]) / lh]
                        nr = [(rb[0] - r_mb[0]) / rw, (rb[1] - r_mb[1]) / rh, (rb[2] - r_mb[0]) / rw, (rb[3] - r_mb[1]) / rh]
                        if max(abs(nl[k] - nr[k]) for k in range(4)) > 0.005:
                            box_changes[bname] = (lb, rb)
                    elif (lb is None) != (rb is None):
                        box_changes[bname] = (lb, rb)
            else:
                for bname in _BOX_NAMES:
                    lb = op_obj["boxes"].get(bname)
                    rb = np_obj["boxes"].get(bname)
                    if (lb is None) != (rb is None):
                        box_changes[bname] = (lb, rb)
            if box_changes:
                diffs.append(
                    _obj_diff(
                        "page_geometry",
                        "pymupdf-object-geometry",
                        "medium",
                        True,
                        op_no,
                        np_no,
                        f"{old_sz[0]}x{old_sz[1]}",
                        f"{new_sz[0]}x{new_sz[1]}",
                        None,
                        None,
                        old_sz,
                        new_sz,
                        {"boxChanges": {k: {"old": v[0], "new": v[1]} for k, v in box_changes.items()}},
                        diff_type="page_structure",
                    )
                )

            # 字体编码 / ToUnicode CMap 完整性单侧损坏检测（精准归属至实际乱码一侧页码）
            old_garbled = bool((op_data or {}).get("garbledNativeText"))
            new_garbled = bool((np_data or {}).get("garbledNativeText"))
            if old_garbled != new_garbled:
                diffs.append(
                    _obj_diff(
                        "font_encoding_cmap",
                        "pymupdf-object-cmap",
                        "high",
                        True,
                        op_no if old_garbled else None,
                        np_no if new_garbled else None,
                        f"readableRatio={(op_data or {}).get('readableRatio', 1.0)}",
                        f"readableRatio={(np_data or {}).get('readableRatio', 1.0)}",
                        None,
                        None,
                        old_sz if old_garbled else None,
                        new_sz if new_garbled else None,
                        {
                            "oldGarbled": old_garbled,
                            "newGarbled": new_garbled,
                            "pairedPage": op_no if new_garbled else np_no,
                            "oldReadableRatio": (op_data or {}).get("readableRatio"),
                            "newReadableRatio": (np_data or {}).get("readableRatio"),
                        },
                    )
                )

        summary = {
            "signatures": {"old": old_sigs, "new": new_sigs},
            "attachments": {"oldCount": len(old_att), "newCount": len(new_att)},
            "ocgs": {"oldCount": len(old_ocg), "newCount": len(new_ocg)},
            "metadataChangedKeys": list(changed_meta.keys()),
            "uninspectedPages": skipped_pages,
        }
        if integrity_issues:
            integrity_state = "failed"
        elif old_sigs["count"] == 0 and new_sigs["count"] == 0:
            integrity_state = "not_present"
        elif any(s.get("isGm") for s in old_sigs["signatures"] + new_sigs["signatures"]):
            # 国密签章已完成 ByteRange 边界与增量篡改核验，但密码学算法诚实标注 UNSUPPORTED_GM_ALGORITHM
            integrity_state = "partial_gm"
        else:
            integrity_state = "verified"

        if identical_bytes or not skipped_pages:
            objects_state = "verified"
        elif confident_pair_count == 0:
            objects_state = "skipped_by_mode"
        else:
            objects_state = "partially_verified"
        return diffs, objects_state, integrity_state, summary
    finally:
        if own_old:
            active_old.close()
        if own_new:
            active_new.close()
