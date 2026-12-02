"""Deterministic builder for the Print-Platform Ground Truth dataset.

IMPORTANT:
- NEVER import `app.services.pdf_compare` or call `compare_pdf_bytes` here.
- NEVER copy, modify, or extract PII from `oldContracts/` or `newContracts/`.
- All Controlled & Adversarial pairs are constructed from desensitized templates
  with exact known coordinates, object mutations, and dual-annotator metadata.
"""

from __future__ import annotations

import datetime
import hashlib
import io
import json
import re
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import pymupdf
import zxingcpp
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import pkcs7
from cryptography.x509.oid import NameOID
from PIL import Image, ImageDraw

from tests.ground_truth.schema import (
    DATASET_VERSION,
    SCHEMA_VERSION,
    sha256_file,
    validate_annotation_record,
    validate_manifest_and_corpus,
)

REVIEW_TS = "2026-11-30T14:00:00+08:00"
PRIMARY_VERIFIER = "deterministic-recipe-builder"
SECONDARY_VERIFIER = "independent-pymupdf-audit"
DEFAULT_REVIEWER = "deterministic-ground-truth-audit"


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[3]


def _gt_root() -> Path:
    return Path(__file__).resolve().parent


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _bbox_dict(x0: float, y0: float, x1: float, y1: float, pw: float, ph: float) -> dict[str, Any]:
    return {
        "x0": round(max(0.0, float(x0)), 2),
        "y0": round(max(0.0, float(y0)), 2),
        "x1": round(min(pw, float(x1)), 2),
        "y1": round(min(ph, float(y1)), 2),
        "page_width": round(float(pw), 2),
        "page_height": round(float(ph), 2),
        "coord_space": "pdf_pt",
    }


def _find_text_bbox(pdf_bytes: bytes, page_no: int, needle: str) -> dict[str, Any]:
    doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    try:
        page = doc[page_no - 1]
        pw, ph = float(page.rect.width), float(page.rect.height)
        hits = page.search_for(needle)
        if not hits and len(needle) > 10:
            hits = page.search_for(needle[:10])
        if hits:
            r = hits[0]
            return _bbox_dict(r.x0, r.y0, r.x1, r.y1, pw, ph)
        # Fallback: scan words
        for w in page.get_text("words") or []:
            if needle in str(w[4]):
                return _bbox_dict(w[0], w[1], w[2], w[3], pw, ph)
        raise RuntimeError(f"Could not locate text {needle!r} on page {page_no}")
    finally:
        doc.close()


def _page_count(pdf_bytes: bytes) -> int:
    doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    try:
        return int(doc.page_count)
    finally:
        doc.close()


def _make_logo_bytes(fmt: str = "PNG", *, variant: int = 0) -> bytes:
    arr = np.full((120, 120, 3), 255, dtype=np.uint8)
    if variant == 0:
        arr[16:104, 16:104] = (32, 88, 210)
        arr[38:82, 38:82] = (240, 246, 255)
        arr[52:68, 52:68] = (32, 88, 210)
    else:
        arr[16:104, 16:104] = (200, 48, 48)
        arr[38:82, 38:82] = (255, 240, 240)
        arr[48:72, 24:96] = (200, 48, 48)
    buf = io.BytesIO()
    Image.fromarray(arr, mode="RGB").save(buf, format=fmt, quality=92 if fmt == "JPEG" else None)
    return buf.getvalue()


def _make_seal_bytes(*, code_text: str = "110101", color: tuple[int, int, int] = (210, 36, 36), alt_inner: bool = False) -> bytes:
    img = Image.new("RGB", (220, 220), (255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.ellipse([12, 12, 208, 208], outline=color, width=6)
    draw.ellipse([24, 24, 196, 196], outline=color, width=2)
    if alt_inner:
        draw.rectangle([78, 78, 142, 142], outline=color, width=5)
    else:
        draw.polygon([(110, 58), (124, 96), (164, 96), (132, 118), (144, 156), (110, 134), (76, 156), (88, 118), (56, 96), (96, 96)], fill=color)
    draw.text((76, 172), code_text, fill=color)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _make_qr_bytes(payload: str) -> bytes:
    img = zxingcpp.write_barcode_to_image(
        zxingcpp.create_barcode(payload, zxingcpp.BarcodeFormat.QRCode),
        scale=5,
    )
    arr = np.asarray(img)
    rgb = np.stack([arr, arr, arr], axis=-1) if arr.ndim == 2 else arr
    buf = io.BytesIO()
    Image.fromarray(rgb.astype(np.uint8), mode="RGB").save(buf, format="PNG")
    return buf.getvalue()


def _draw_bordered_table(
    page: pymupdf.Page,
    headers: list[str],
    rows: list[list[str]],
    *,
    x0: float = 60.0,
    y0: float = 120.0,
    col_widths: list[float] | None = None,
    row_h: float = 28.0,
    fontname: str = "china-ss",
    fontsize: float = 10.0,
) -> dict[tuple[int, int], tuple[float, float, float, float]]:
    """Draw a bordered table and return exact cell rects keyed by (row_idx_including_header, col_idx)."""
    all_rows = [headers] + rows
    ncols = len(headers)
    widths = col_widths or [150.0] * ncols
    boxes: dict[tuple[int, int], tuple[float, float, float, float]] = {}
    for r_idx, row in enumerate(all_rows):
        ry0 = y0 + r_idx * row_h
        ry1 = ry0 + row_h
        cx = x0
        for c_idx, cell in enumerate(row):
            cw = widths[c_idx]
            rx0, rx1 = cx, cx + cw
            page.draw_rect(pymupdf.Rect(rx0, ry0, rx1, ry1), color=(0.15, 0.2, 0.3), width=0.8)
            page.insert_text(pymupdf.Point(rx0 + 6, ry0 + row_h * 0.64), str(cell), fontname=fontname, fontsize=fontsize)
            boxes[(r_idx, c_idx)] = (rx0, ry0, rx1, ry1)
            cx = rx1
    return boxes


def _rasterize_doc_to_image_pdf(
    src_bytes: bytes,
    *,
    dpi: int = 180,
    shift_pt: tuple[float, float] = (0.0, 0.0),
    garbled_text_overlay: str = "",
) -> bytes:
    src = pymupdf.open(stream=src_bytes, filetype="pdf")
    out = pymupdf.open()
    scale = dpi / 72.0
    try:
        for page in src:
            pw, ph = float(page.rect.width), float(page.rect.height)
            pix = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
            new_p = out.new_page(width=pw, height=ph)
            dx, dy = shift_pt
            new_p.insert_image(pymupdf.Rect(dx, dy, pw + dx, ph + dy), pixmap=pix)
            if garbled_text_overlay:
                new_p.insert_text(pymupdf.Point(40, 40), garbled_text_overlay, fontname="helv", fontsize=8, render_mode=3)
        return out.tobytes(garbage=3, deflate=True)
    finally:
        src.close()
        out.close()


def _sign_pdf_detached_rsa(doc: pymupdf.Document, page_index: int = 0) -> bytes:
    """Attach a real detached PKCS#7 SHA-256 RSA-2048 signature covering exact ByteRange."""
    doc.set_metadata({"producer": "PrintPlatform-SigHost-AAAA", "title": "SignedPolicyFixture"})
    page = doc[page_index]
    sig_xref = doc.get_new_xref()
    br_placeholder = "[1000000000 1000000000 1000000000 1000000000]"
    hex_placeholder = "<" + ("AB" * 2048) + ">"
    doc.update_object(
        sig_xref,
        f"<< /Type /Sig /Filter /Adobe.PPKLite /SubFilter /adbe.pkcs7.detached /ByteRange {br_placeholder} /Contents {hex_placeholder} /Reason (Policy Issuance Signature) >>",
    )
    w_xref = doc.get_new_xref()
    doc.update_object(
        w_xref,
        f"<< /Type /Annot /Subtype /Widget /FT /Sig /T (InsurerDigitalSeal) /V {sig_xref} 0 R /P {page.xref} 0 R /Rect [390 660 510 760] /F 4 >>",
    )
    existing_annots = doc.xref_get_key(page.xref, "Annots")
    if existing_annots[0] == "array":
        inner = existing_annots[1].strip()[1:-1].strip()
        ann_str = f"[{inner} {w_xref} 0 R]" if inner else f"[{w_xref} 0 R]"
    else:
        ann_str = f"[{w_xref} 0 R]"
    doc.xref_set_key(page.xref, "Annots", ann_str)
    doc.xref_set_key(doc.pdf_catalog(), "AcroForm", f"<< /Fields [{w_xref} 0 R] /SigFlags 3 >>")

    raw = bytearray(doc.tobytes(garbage=0, deflate=True))
    br_bytes = br_placeholder.encode("ascii")
    ct_bytes = hex_placeholder.encode("ascii")
    br_pos = raw.find(br_bytes)
    ct_pos = raw.find(ct_bytes)
    if br_pos < 0 or ct_pos < 0:
        raise RuntimeError("Failed to locate signature placeholders in serialized PDF")
    offset1 = ct_pos
    offset2 = ct_pos + len(ct_bytes)
    len2 = len(raw) - offset2
    br_actual = f"[0 {offset1:010d} {offset2:010d} {len2:010d}"
    br_actual = br_actual + (" " * (len(br_bytes) - 1 - len(br_actual))) + "]"
    assert len(br_actual) == len(br_bytes)
    raw[br_pos : br_pos + len(br_bytes)] = br_actual.encode("ascii")

    signed_payload = bytes(raw[:offset1] + raw[offset2:])
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = issuer = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "PrintPlatform-Test-CA")])
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(key.public_key())
        .serial_number(2026113001)
        .not_valid_before(datetime.datetime(2026, 1, 1, tzinfo=datetime.timezone.utc))
        .not_valid_after(datetime.datetime(2036, 1, 1, tzinfo=datetime.timezone.utc))
        .sign(key, hashes.SHA256())
    )
    sig_der = (
        pkcs7.PKCS7SignatureBuilder()
        .set_data(signed_payload)
        .add_signer(cert, key, hashes.SHA256())
        .sign(serialization.Encoding.DER, [pkcs7.PKCS7Options.DetachedSignature, pkcs7.PKCS7Options.Binary])
    )
    sig_hex = sig_der.hex().upper().encode("ascii")
    padded_hex = sig_hex + (b"0" * (4096 - len(sig_hex)))
    assert len(padded_hex) == 4096
    raw[ct_pos + 1 : ct_pos + 1 + 4096] = padded_hex
    return bytes(raw)


def _diff_item(
    diff_id: str,
    old_page: int | None,
    new_page: int | None,
    diff_type: str,
    severity: str,
    old_value: str,
    new_value: str,
    old_bbox: dict[str, Any] | None,
    new_bbox: dict[str, Any] | None,
    *,
    is_material: bool = True,
    is_expected_difference: bool = True,
    is_in_scope: bool = True,
    is_visible: bool = True,
    related_object_type: str = "text_run",
    summary: str = "",
    status: str = "confirmed",
    reviewer: str = DEFAULT_REVIEWER,
) -> dict[str, Any]:
    return {
        "difference_id": diff_id,
        "old_page": old_page,
        "new_page": new_page,
        "difference_type": diff_type,
        "severity": severity,
        "old_value": old_value,
        "new_value": new_value,
        "old_bbox": old_bbox,
        "new_bbox": new_bbox,
        "is_material": is_material,
        "is_expected_difference": is_expected_difference,
        "is_in_scope": is_in_scope,
        "is_visible": is_visible,
        "related_object_type": related_object_type,
        "semantic_change_summary": summary or f"{diff_type}: {old_value!r} -> {new_value!r}",
        "annotation_status": status,
        "reviewer": reviewer,
        "review_timestamp": REVIEW_TS,
    }


def _page_map_1to1(count: int, *, status: str = "confirmed", note: str = "Aligned 1:1 page pair") -> list[dict[str, Any]]:
    return [
        {
            "relation_id": f"PM-{i:03d}",
            "relation_type": "one_to_one",
            "old_pages": [i],
            "new_pages": [i],
            "old_page": i,
            "new_page": i,
            "annotation_status": status,
            "notes": note,
        }
        for i in range(1, count + 1)
    ]


def _qc_block(mode: str = "deterministic_construction_verified", uncertainties: list[str] | None = None) -> dict[str, Any]:
    if mode == "structural_verified_plus_pending_dual_human_review":
        return {
            "annotation_mode": mode,
            "dual_human_review_status": "pending_dual_human_review",
            "raw_annotations": [
                {"annotator": PRIMARY_VERIFIER, "timestamp": REVIEW_TS, "status": "structural_audit_submitted"},
                {"annotator": SECONDARY_VERIFIER, "timestamp": REVIEW_TS, "status": "structural_audit_submitted"},
                {"annotator": "human-reviewer-slot-1", "timestamp": None, "status": "pending"},
                {"annotator": "human-reviewer-slot-2", "timestamp": None, "status": "pending"},
            ],
            "arbitration_record": {
                "arbitrator": "human-arbitrator-slot",
                "timestamp": None,
                "resolution": "pending_dual_human_review_structural_baseline_verified",
            },
            "known_uncertainties": uncertainties or [],
        }
    return {
        "annotation_mode": mode,
        "raw_annotations": [
            {"annotator": PRIMARY_VERIFIER, "timestamp": REVIEW_TS, "status": "submitted"},
            {"annotator": SECONDARY_VERIFIER, "timestamp": REVIEW_TS, "status": "submitted"},
        ],
        "arbitration_record": {
            "arbitrator": DEFAULT_REVIEWER,
            "timestamp": REVIEW_TS,
            "resolution": "confirmed_by_recipe_and_inspection" if not uncertainties else "partial_confirmed_with_explicit_uncertainty",
        },
        "known_uncertainties": uncertainties or [],
    }


def _build_record(
    *,
    pair_id: str,
    tier: str,
    split: str,
    template_family_id: str,
    source_lineage_id: str,
    scenario_tags: list[str],
    old_rel_path: str,
    new_rel_path: str,
    old_sha: str,
    new_sha: str,
    old_pages: int,
    new_pages: int,
    external_gitignored: bool,
    source_type: str,
    desensitization_status: str,
    process_desc: str,
    expected_verdict: str,
    comparison_scope: str,
    page_mapping: list[dict[str, Any]],
    differences: list[dict[str, Any]],
    qc: dict[str, Any],
) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "dataset_version": DATASET_VERSION,
        "document_pair_id": pair_id,
        "dataset_tier": tier,
        "split": split,
        "template_family_id": template_family_id,
        "source_lineage_id": source_lineage_id,
        "scenario_tags": scenario_tags,
        "old_pdf": {
            "path": old_rel_path,
            "sha256": old_sha,
            "page_count": old_pages,
            "external_gitignored": external_gitignored,
            "source_type": source_type,
            "desensitization_status": desensitization_status,
        },
        "new_pdf": {
            "path": new_rel_path,
            "sha256": new_sha,
            "page_count": new_pages,
            "external_gitignored": external_gitignored,
            "source_type": source_type,
            "desensitization_status": desensitization_status,
        },
        "old_pdf_hash": old_sha,
        "new_pdf_hash": new_sha,
        "generation_or_modification_process": process_desc,
        "expected_verdict": expected_verdict,
        "comparison_scope": comparison_scope,
        "page_mapping_ground_truth": page_mapping,
        "differences": differences,
        "quality_control": qc,
    }


# ---------------------------------------------------------------------------
# Template Builders (Strictly Disjoint Template Families Across Splits)
# ---------------------------------------------------------------------------

def _tpl_dev_life_a4(
    *,
    policy_no: str = "8809010001",
    amount: str = "100,000.00",
    premium: str = "5,000.00",
    eff_date: str = "2026-03-01",
    year3_cash: str = "25,600.00",
    swap_table_order: bool = False,
    logo_fmt: str = "PNG",
    shift_paragraphs: float = 0.0,
    alt_seal: bool = False,
    borderless_transposed_table: bool = False,
) -> bytes:
    doc = pymupdf.open()
    # Page 1: Cover / Policy Schedule
    p1 = doc.new_page(width=595, height=842)
    p1.insert_image(pymupdf.Rect(60, 40, 120, 100), stream=_make_logo_bytes(logo_fmt, variant=0))
    p1.insert_text((140, 68), "瑞智核芯人寿保险电子保单（测试模板 A）", fontname="china-ss", fontsize=15)
    p1.insert_text((60, 130), f"保单合同号：{policy_no}", fontname="china-ss", fontsize=11)
    p1.insert_text((60, 155), "投保人姓名：张测试    被保险人姓名：张测试", fontname="china-ss", fontsize=11)
    p1.insert_text((60, 180), f"合同生效日期：{eff_date}", fontname="china-ss", fontsize=11)
    p1.insert_text((60, 205), f"基本保险金额：{amount}元", fontname="china-ss", fontsize=11)
    p1.insert_text((60, 230), f"首期保险费合计：{premium}元", fontname="china-ss", fontsize=11)
    if borderless_transposed_table:
        p1.insert_text((60, 290), "保障责任项", fontname="china-ss", fontsize=10)
        p1.insert_text((240, 290), "给付标准", fontname="china-ss", fontsize=10)
        p1.insert_text((60, 325), "住院医疗费用", fontname="china-ss", fontsize=10)
        p1.insert_text((240, 325), "50,000.00", fontname="china-ss", fontsize=10)
        p1.insert_text((60, 360), "重疾定额给付", fontname="china-ss", fontsize=10)
        p1.insert_text((240, 360), "10,000.00", fontname="china-ss", fontsize=10)
    else:
        _draw_bordered_table(
            p1,
            ["保障责任项", "给付标准"],
            [["住院医疗费用", "10,000.00"], ["重疾定额给付", "50,000.00"]],
            x0=60,
            y0=275,
            col_widths=[180, 160],
        )

    # Page 2: Cash value table
    p2 = doc.new_page(width=595, height=842)
    p2.insert_text((60, 60), "现金价值表（测试模板 A）", fontname="china-ss", fontsize=13)
    if swap_table_order:
        _draw_bordered_table(
            p2,
            ["现金价值", "保单年度"],
            [["16,200.00", "2"], ["8,400.00", "1"], [year3_cash, "3"]],
            x0=60,
            y0=110,
            col_widths=[180, 150],
        )
    else:
        _draw_bordered_table(
            p2,
            ["保单年度", "现金价值"],
            [["1", "8,400.00"], ["2", "16,200.00"], ["3", year3_cash]],
            x0=60,
            y0=110,
            col_widths=[150, 180],
        )

    # Page 3: Clauses + Seal
    p3 = doc.new_page(width=595, height=842)
    p3.insert_text((60, 55), "第三页 保险条款与印章页", fontname="china-ss", fontsize=13)
    paras = [
        "第一条 保险合同构成：本合同由电子保单及所附条款组成。",
        "第二条 犹豫期约定：自签收本合同之日起15日内为犹豫期。",
        "第三条 保险费交纳：投保人应当按照约定按期足额交纳保费。",
        "第四条 宽限期约定：分期支付保险费的，宽限期为60日。",
        "第五条 合同解除权：犹豫期后解除合同将退还现金价值。",
    ]
    for idx, txt in enumerate(paras):
        y = 110 + idx * 75 + shift_paragraphs
        p3.insert_text((60, y), txt, fontname="china-ss", fontsize=10.5)
    # Small seal placed in whitespace between paragraph 2 and 3 (around y=215..270)
    p3.insert_image(
        pymupdf.Rect(420, 200, 495, 275),
        stream=_make_seal_bytes(code_text="110999" if alt_seal else "110101", alt_inner=alt_seal),
    )
    raw = doc.tobytes(garbage=3, deflate=True)
    doc.close()
    return raw


def _tpl_dev_health_2col(
    *,
    policy_no: str = "8809020001",
    clause_wait: str = "等待期90日",
    alt_qr_diagram: bool = False,
    delete_p3: bool = False,
    insert_rider_p5: bool = False,
    extra_pages: int = 0,
    insert_two_notices_after_p1: bool = False,
    mutate_p6_amount: str = "80,000.00",
) -> bytes:
    doc = pymupdf.open()
    # Page 1
    p1 = doc.new_page(width=595, height=842)
    p1.insert_text((60, 60), f"健康保障电子保单（双栏测试模板 B） 合同号：{policy_no}", fontname="china-ss", fontsize=13)
    p1.insert_text((60, 105), "投保人：王样本    保险期间：一年期", fontname="china-ss", fontsize=10.5)

    if insert_two_notices_after_p1:
        for k in (1, 2):
            pn = doc.new_page(width=595, height=842)
            pn.insert_text((60, 80), f"新增投保告知附页 {k}（页面插入测试）", fontname="china-ss", fontsize=13)
            pn.insert_text((60, 120), f"请阅读第{k}项健康告知补充说明事项。", fontname="china-ss", fontsize=10.5)

    # Page 2: Two-column clauses
    p2 = doc.new_page(width=595, height=842)
    p2.insert_text((60, 50), "医疗保险责任双栏条款总纲与保障范围说明书正文标题", fontname="china-ss", fontsize=13)
    for y, t in [(110, "第一条 左栏投保生效日期自次日零时起算。"), (170, "第二条 左栏基本保额按合同约定给付。"), (230, "第三条 左栏免赔额标准按年度累计计算。")]:
        p2.insert_text((55, y), t, fontname="china-ss", fontsize=9.5)
    for y, t in [(110, "第四条 右栏医院范围限于二级及以上公立医院。"), (170, f"第五条 右栏疾病{clause_wait}内不承担责任。"), (230, "第六条 右栏理赔申请应于出险后十日内通知。")]:
        p2.insert_text((325, y), t, fontname="china-ss", fontsize=9.5)

    # Page 3 (can be deleted)
    if not delete_p3:
        p3 = doc.new_page(width=595, height=842)
        p3.insert_text((60, 60), "第三部分 保障示意图与验真二维码", fontname="china-ss", fontsize=13)
        p3.insert_image(pymupdf.Rect(60, 110, 220, 270), stream=_make_logo_bytes("PNG", variant=1 if alt_qr_diagram else 0))
        qr_url = "https://verify.ruizhong.test/pol/alt-999" if alt_qr_diagram else "https://verify.ruizhong.test/pol/880902006"
        p3.insert_image(pymupdf.Rect(300, 110, 420, 230), stream=_make_qr_bytes(qr_url))

    # Page 4
    p4 = doc.new_page(width=595, height=842)
    p4.insert_text((60, 60), "第四部分 特别约定与服务指引", fontname="china-ss", fontsize=13)
    p4.insert_text((60, 110), "本保单支持全国通赔服务，客服热线95300。", fontname="china-ss", fontsize=10.5)

    # Page 5+ for multi-page cascade test
    for idx in range(extra_pages):
        px = doc.new_page(width=595, height=842)
        px.insert_text((60, 60), f"标准医疗条款附页 第{idx + 1}节", fontname="china-ss", fontsize=13)
        px.insert_text((60, 105), "本节列明标准医疗保险责任释义与常用医疗术语说明，适用于全部被保险人。", fontname="china-ss", fontsize=10)
        if idx == 1:
            px.insert_text((60, 150), f"恶性肿瘤住院津贴年度限额：{mutate_p6_amount}元", fontname="china-ss", fontsize=11)
        else:
            px.insert_text((60, 150), f"通用保障条文编号 CLAUSE-STD-0{idx + 1}：按标准比例给付。", fontname="china-ss", fontsize=10.5)

    if insert_rider_p5:
        p_ins = doc.new_page(width=595, height=842)
        p_ins.insert_text((60, 60), "新增附加住院津贴特约页面", fontname="china-ss", fontsize=13)
        p_ins.insert_text((60, 110), "附加每日住院津贴给付标准：200.00元/日。", fontname="china-ss", fontsize=10.5)

    raw = doc.tobytes(garbage=3, deflate=True)
    doc.close()
    return raw


def _tpl_dev_form_a4(*, pay_account: str = "6222020000112233", auto_renewal: str = "YES", hidden_code: str = "INTERNAL_RATE_CODE=A01") -> bytes:
    doc = pymupdf.open()
    p1 = doc.new_page(width=595, height=842)
    p1.insert_text((60, 60), "电子投保单及批改回执（表单模板 C）", fontname="china-ss", fontsize=14)
    p1.insert_text((60, 100), "投保人：赵演练    合同号：8809030001", fontname="china-ss", fontsize=11)
    p1.insert_text((60, 145), "交费银行账号：", fontname="china-ss", fontsize=10.5)
    p1.insert_text((60, 195), "自动续保标志：", fontname="china-ss", fontsize=10.5)
    p1.insert_text((60, 260), hidden_code, fontname="helv", fontsize=9, render_mode=3)

    w1 = pymupdf.Widget()
    w1.field_name = "PayAccount"
    w1.field_type = pymupdf.PDF_WIDGET_TYPE_TEXT
    w1.field_value = pay_account
    w1.rect = pymupdf.Rect(160, 130, 360, 154)
    p1.add_widget(w1)

    w2 = pymupdf.Widget()
    w2.field_name = "AutoRenewal"
    w2.field_type = pymupdf.PDF_WIDGET_TYPE_TEXT
    w2.field_value = auto_renewal
    w2.rect = pymupdf.Rect(160, 180, 260, 204)
    p1.add_widget(w2)

    p2 = doc.new_page(width=595, height=842)
    p2.insert_text((60, 60), "第二页 投保人声明与授权", fontname="china-ss", fontsize=13)
    p2.insert_text((60, 110), "本人确认上述电子投保信息真实有效。", fontname="china-ss", fontsize=10.5)
    raw = doc.tobytes(garbage=3, deflate=True)
    doc.close()
    return raw


def _tpl_val_annuity_b5l(
    *,
    policy_no: str = "8809110001",
    annuity_amt: str = "18,000.00",
    endorse_dy: float = 0.0,
    compress: bool = True,
) -> bytes:
    doc = pymupdf.open()
    p1 = doc.new_page(width=708.7, height=498.9)
    p1.insert_text((50, 50), "年金保险电子保险单（B5横版校验模板 D）", fontname="china-ss", fontsize=14)
    p1.insert_text((50, 95), f"保单合同号：{policy_no}    被保险人：周校验", fontname="china-ss", fontsize=11)
    p1.insert_text((50, 130), f"年领年金标准：{annuity_amt}元", fontname="china-ss", fontsize=11)
    p1.insert_text((50, 175 + endorse_dy), "特别约定：本合同年金领取方式为每年领取一次，直至终身。", fontname="china-ss", fontsize=10.5)

    p2 = doc.new_page(width=708.7, height=498.9)
    p2.insert_text((50, 50), "年金利益演示与现金价值简表", fontname="china-ss", fontsize=13)
    _draw_bordered_table(
        p2,
        ["保单年度", "生存年金", "现金价值"],
        [["1", annuity_amt, "62,000.00"], ["2", "19,000.00", "74,500.00"]],
        x0=50,
        y0=95,
        col_widths=[120, 180, 180],
    )

    p3 = doc.new_page(width=708.7, height=498.9)
    p3.insert_text((50, 50), "客户服务提示", fontname="china-ss", fontsize=13)
    p3.insert_text((50, 100), "可通过官方平台自助办理保全变更。", fontname="china-ss", fontsize=10.5)
    raw = doc.tobytes(garbage=3 if compress else 0, deflate=compress)
    doc.close()
    return raw


def _tpl_val_group_a4(
    *,
    exclusion_has_not: bool = True,
    benefit_limit: str = "50,000.00",
    split_merge_variant: bool = False,
) -> bytes:
    doc = pymupdf.open()
    p1 = doc.new_page(width=595, height=842)
    p1.insert_text((60, 60), "团体意外伤害电子保单（校验模板 E）", fontname="china-ss", fontsize=14)
    p1.insert_text((60, 100), "投保单位：吴基准测试公司    合同号：8809120001", fontname="china-ss", fontsize=11)
    neg = "不" if exclusion_has_not else ""
    p1.insert_text((60, 145), f"责任免除：因酒后驾驶导致事故本公司{neg}承担保险责任。", fontname="china-ss", fontsize=11)
    _draw_bordered_table(
        p1,
        ["保障责任", "给付限额", "免赔额"],
        [["意外伤害医疗", benefit_limit, "100.00"], ["意外住院津贴", "15,000.00", "0.00"], ["救护车费用", "2,000.00", "0.00"]],
        x0=60,
        y0=200,
        col_widths=[160, 140, 110],
    )

    if split_merge_variant:
        # New version: old P2 split into New P2 + New P3; old P3 + P4 merged into New P4
        p2a = doc.new_page(width=595, height=842)
        p2a.insert_text((60, 70), "PART-SPLIT-SECTION-ALPHA-1001：团体被保险人名录说明第一部分。", fontname="china-ss", fontsize=11)
        p2b = doc.new_page(width=595, height=842)
        p2b.insert_text((60, 70), "PART-SPLIT-SECTION-BETA-2002：团体被保险人职业类别补充说明。", fontname="china-ss", fontsize=11)
        p3m = doc.new_page(width=595, height=842)
        p3m.insert_text((60, 70), "PART-MERGE-SECTION-GAMMA-3003：理赔申请所需材料清单。", fontname="china-ss", fontsize=11)
        p3m.insert_text((60, 130), "PART-MERGE-SECTION-DELTA-4004：争议处理与管辖法院约定。", fontname="china-ss", fontsize=11)
    else:
        p2 = doc.new_page(width=595, height=842)
        p2.insert_text((60, 70), "PART-SPLIT-SECTION-ALPHA-1001：团体被保险人名录说明第一部分。", fontname="china-ss", fontsize=11)
        p2.insert_text((60, 130), "PART-SPLIT-SECTION-BETA-2002：团体被保险人职业类别补充说明。", fontname="china-ss", fontsize=11)
        p3 = doc.new_page(width=595, height=842)
        p3.insert_text((60, 70), "PART-MERGE-SECTION-GAMMA-3003：理赔申请所需材料清单。", fontname="china-ss", fontsize=11)
        p4 = doc.new_page(width=595, height=842)
        p4.insert_text((60, 70), "PART-MERGE-SECTION-DELTA-4004：争议处理与管辖法院约定。", fontname="china-ss", fontsize=11)

    raw = doc.tobytes(garbage=3, deflate=True)
    doc.close()
    return raw


def _tpl_val_endorse_a4(
    *,
    uri: str = "https://verify.ruizhong.test/v1",
    csv_payload: bytes = b"year,cash_value\n1,12000\n2,24000\n",
    add_review_annot: bool = False,
    mutate_widget_value_only: str | None = None,
) -> bytes:
    doc = pymupdf.open()
    p1 = doc.new_page(width=595, height=842)
    p1.insert_text((60, 60), "保单批单及附件对象页（校验模板 F）", fontname="china-ss", fontsize=14)
    p1.insert_text((60, 100), "投保人：郑复核    保单号：8809130001", fontname="china-ss", fontsize=11)
    p1.insert_text((60, 145), "在线验真入口：点击访问电子保单验真中心", fontname="china-ss", fontsize=10.5)
    p1.insert_link({"kind": pymupdf.LINK_URI, "from": pymupdf.Rect(145, 132, 320, 152), "uri": uri})

    p1.insert_text((60, 195), "受益人分配比例：", fontname="china-ss", fontsize=10.5)
    w = pymupdf.Widget()
    w.field_name = "BeneficiaryShare"
    w.field_type = pymupdf.PDF_WIDGET_TYPE_TEXT
    w.field_value = "100%"
    w.rect = pymupdf.Rect(175, 180, 265, 204)
    p1.add_widget(w)

    doc.embfile_add("rate_table.csv", csv_payload, filename="rate_table.csv", desc="Actuarial schedule")
    if add_review_annot:
        p1.add_text_annot(pymupdf.Point(420, 185), "核保批注：已核实受益人比例")

    raw = doc.tobytes(garbage=3, deflate=True)
    doc.close()
    if mutate_widget_value_only is not None:
        d2 = pymupdf.open(stream=raw, filetype="pdf")
        wxref = list(d2[0].widgets())[0].xref
        d2.xref_set_key(wxref, "V", f"({mutate_widget_value_only})")
        raw = d2.tobytes()
        d2.close()
    return raw


def _tpl_blind_ci_letter(
    *,
    policy_no: str = "8809210001",
    id_no: str = "110101198805051234",
    ci_amount: str = "500,000.00",
    eff_date: str = "2026-06-15",
    wait_clause: str = "本合同重大疾病等待期为90日。",
    hybrid_small_image_amount: str | None = None,
) -> bytes:
    doc = pymupdf.open()
    p1 = doc.new_page(width=612, height=792)
    p1.insert_text((56, 56), "重大疾病电子保险合同（盲测模板 G · Letter）", fontname="china-ss", fontsize=14)
    p1.insert_text((56, 96), f"合同编号：{policy_no}    投保人：冯盲测", fontname="china-ss", fontsize=11)
    p1.insert_text((56, 122), f"证件号码：{id_no}", fontname="china-ss", fontsize=11)
    p1.insert_text((56, 148), f"生效日期：{eff_date}", fontname="china-ss", fontsize=11)
    p1.insert_text((56, 174), f"重疾保额：{ci_amount}元", fontname="china-ss", fontsize=11)
    p1.insert_text((56, 206), wait_clause, fontname="china-ss", fontsize=11)

    if hybrid_small_image_amount is not None:
        prose = (
            "本页包含超过两百字的清晰原生矢量合同正文条款，用于构造图文混排页面。\n"
            "第一条 保障范围涵盖合同约定的恶性肿瘤、急性心肌梗死及脑中风后遗症等重大疾病。\n"
            "第二条 被保险人经专科医生明确诊断初次发生合同约定重大疾病的，本公司按约定给付保险金。\n"
            "第三条 投保人或被保险人应当在知道保险事故发生后及时通知本公司以便理赔审核。"
        )
        p1.insert_text((56, 245), prose, fontname="china-ss", fontsize=10)
        # Render a crisp 220x140pt (<12% page area) embedded endorsement card via PyMuPDF
        card_doc = pymupdf.open()
        cp = card_doc.new_page(width=220, height=140)
        cp.draw_rect(pymupdf.Rect(4, 4, 216, 136), color=(0.1, 0.1, 0.1), width=2)
        cp.insert_text((18, 46), "特约扫描件批注卡", fontname="china-ss", fontsize=13)
        cp.insert_text((18, 92), f"加保金额：{hybrid_small_image_amount}", fontname="china-ss", fontsize=14)
        pix = cp.get_pixmap(matrix=pymupdf.Matrix(2.5, 2.5), alpha=False)
        card_doc.close()
        # Area = 200*120 = 24,000 / (612*792=484,704) ~= 4.95% (well below 18% single-image threshold!)
        p1.insert_image(pymupdf.Rect(56, 420, 256, 540), pixmap=pix)

    p2 = doc.new_page(width=612, height=792)
    p2.insert_text((56, 56), "第二页 轻症疾病责任说明", fontname="china-ss", fontsize=13)
    p2.insert_text((56, 100), "轻症疾病累计给付以三次为限。", fontname="china-ss", fontsize=10.5)

    p3 = doc.new_page(width=612, height=792)
    p3.insert_text((56, 56), "第三页 客户回执确认联", fontname="china-ss", fontsize=13)
    p3.insert_text((56, 100), "请核对上述保单要素并留存电子凭证。", fontname="china-ss", fontsize=10.5)
    raw = doc.tobytes(garbage=3, deflate=True)
    doc.close()
    return raw


def _tpl_blind_pension_a4(
    *,
    p1_rows: list[list[str]],
    p2_rows: list[list[str]],
    alt_seal: bool = False,
    rotate_p2: int = 0,
    resize_p3_trim: bool = False,
    reorder_annex_pages: bool = False,
    draw_red_slash_in_table: bool = False,
) -> bytes:
    doc = pymupdf.open()
    p1 = doc.new_page(width=595, height=842)
    p1.insert_text((60, 50), "养老年金保险电子保单（盲测模板 H） 投保人：陈独立", fontname="china-ss", fontsize=13)
    _draw_bordered_table(p1, ["保单年度", "养老金现金价值"], p1_rows, x0=60, y0=95, col_widths=[160, 200])

    p2 = doc.new_page(width=595, height=842)
    p2.insert_text((60, 50), "养老年金现金价值续表与电子印章页", fontname="china-ss", fontsize=13)
    _draw_bordered_table(p2, ["保单年度", "养老金现金价值"], p2_rows, x0=60, y0=95, col_widths=[160, 200])
    if draw_red_slash_in_table:
        # Draw a red vector cancellation line inside the bordered table interior
        p2.draw_line(pymupdf.Point(75, 125), pymupdf.Point(405, 175), color=(0.85, 0.1, 0.1), width=3.0)
    p2.insert_image(
        pymupdf.Rect(380, 520, 490, 630),
        stream=_make_seal_bytes(code_text="310888" if alt_seal else "310101", alt_inner=alt_seal),
    )
    if rotate_p2:
        p2.set_rotation(rotate_p2)

    p3 = doc.new_page(width=620 if resize_p3_trim else 595, height=860 if resize_p3_trim else 842)
    p3.insert_text((60, 60), "附表一 养老年金领取标准附表", fontname="china-ss", fontsize=13)
    p3.insert_text((60, 105), "附表编码 ANNEX-01：标准领取年龄60周岁，基准系数1.00。", fontname="china-ss", fontsize=10.5)
    p3.insert_text((60, 140), "通用注释：本附表各项参数适用于个人养老年金主险责任。", fontname="china-ss", fontsize=10.5)
    if resize_p3_trim:
        p3.set_trimbox(pymupdf.Rect(18, 18, 602, 842))

    p4 = doc.new_page(width=595, height=842)
    p4.insert_text((60, 60), "附表二 养老年金领取标准附表", fontname="china-ss", fontsize=13)
    p4.insert_text((60, 105), "附表编码 ANNEX-02：标准领取年龄65周岁，基准系数1.25。", fontname="china-ss", fontsize=10.5)
    p4.insert_text((60, 140), "通用注释：本附表各项参数适用于个人养老年金主险责任。", fontname="china-ss", fontsize=10.5)

    if reorder_annex_pages:
        doc.move_page(3, 2)

    raw = doc.tobytes(garbage=3, deflate=True)
    doc.close()
    return raw


def _tpl_blind_sig_a4(
    *,
    draft_layer_on: bool = False,
    with_signature: bool = False,
    tamper_signed_bytes: bool = False,
    renumber_recompress: bool = False,
) -> bytes:
    doc = pymupdf.open()
    p1 = doc.new_page(width=595, height=842)
    p1.insert_text((60, 60), "终身寿险电子保单（盲测模板 I · 图层与签章）", fontname="china-ss", fontsize=14)
    p1.insert_text((60, 105), "保单合同号：8809230001    投保人：褚签章", fontname="china-ss", fontsize=11)
    p1.insert_text((60, 135), "基本保险金额：800,000.00元    交费方式：年交", fontname="china-ss", fontsize=11)
    p1.insert_image(pymupdf.Rect(390, 660, 500, 760), stream=_make_seal_bytes(code_text="440101"))

    if draft_layer_on is not None:
        ocg = doc.add_ocg("VoidDraftStamp", config=-1, on=bool(draft_layer_on), intent="View", usage="View")
        p1.insert_text((180, 380), "DRAFT-PREVIEW-ONLY", fontname="helv", fontsize=22, color=(0.8, 0.2, 0.2), oc=ocg)

    if with_signature:
        raw = _sign_pdf_detached_rsa(doc, page_index=0)
        doc.close()
        if tamper_signed_bytes:
            tampered = raw.replace(b"PrintPlatform-SigHost-AAAA", b"PrintPlatform-SigHost-AAAB", 1)
            assert tampered != raw
            return tampered
        return raw

    if renumber_recompress:
        # Inject dead unreferenced objects & save uncompressed without garbage collection
        unused_xref = doc.get_new_xref()
        doc.update_object(unused_xref, "<< /Type /Note /Unused true >>")
        raw = doc.tobytes(garbage=0, deflate=False)
    else:
        raw = doc.tobytes(garbage=4, deflate=True)
    doc.close()
    return raw


# ---------------------------------------------------------------------------
# Builder Entry Point
# ---------------------------------------------------------------------------

def build_all() -> dict[str, Any]:
    repo_root = _repo_root()
    gt_root = _gt_root()
    pdf_root = gt_root / "pdfs"
    ann_root = gt_root / "annotations"

    records: list[dict[str, Any]] = []

    def save_synthetic_pair(
        *,
        pair_id: str,
        tier: str,
        split: str,
        template_family_id: str,
        source_lineage_id: str,
        scenario_tags: list[str],
        old_bytes: bytes,
        new_bytes: bytes,
        process_desc: str,
        expected_verdict: str,
        comparison_scope: str,
        page_mapping: list[dict[str, Any]],
        differences: list[dict[str, Any]],
        uncertainties: list[str] | None = None,
    ) -> None:
        pair_dir = pdf_root / tier / pair_id
        pair_dir.mkdir(parents=True, exist_ok=True)
        old_file = pair_dir / "old.pdf"
        new_file = pair_dir / "new.pdf"
        old_file.write_bytes(old_bytes)
        new_file.write_bytes(new_bytes)
        rec = _build_record(
            pair_id=pair_id,
            tier=tier,
            split=split,
            template_family_id=template_family_id,
            source_lineage_id=source_lineage_id,
            scenario_tags=scenario_tags,
            old_rel_path=old_file.relative_to(repo_root).as_posix(),
            new_rel_path=new_file.relative_to(repo_root).as_posix(),
            old_sha=_sha256_bytes(old_bytes),
            new_sha=_sha256_bytes(new_bytes),
            old_pages=_page_count(old_bytes),
            new_pages=_page_count(new_bytes),
            external_gitignored=False,
            source_type="synthetic_desensitized_template",
            desensitization_status="synthetic_no_pii",
            process_desc=process_desc,
            expected_verdict=expected_verdict,
            comparison_scope=comparison_scope,
            page_mapping=page_mapping,
            differences=differences,
            qc=_qc_block(uncertainties=uncertainties),
        )
        records.append(rec)

    # ==================== A. CONTROLLED DATASET (24 PAIRS) ====================

    # --- Controlled / dev (10) ---
    c_dev0_old = _tpl_dev_life_a4(logo_fmt="PNG")
    c_dev0_new = _tpl_dev_life_a4(logo_fmt="JPEG")
    save_synthetic_pair(
        pair_id="CTL-DEV-000",
        tier="controlled",
        split="dev",
        template_family_id="TPL-DEV-LIFE-A4",
        source_lineage_id="LIN-CTL-DEV-000",
        scenario_tags=["zero_diff_recompression"],
        old_bytes=c_dev0_old,
        new_bytes=c_dev0_new,
        process_desc="Identical 3-page policy; embedded logo encoded as PNG in old.pdf vs JPEG Q92 in new.pdf.",
        expected_verdict="CONSISTENT",
        comparison_scope="content_and_visual",
        page_mapping=_page_map_1to1(3),
        differences=[],
    )

    c_dev1_old = _tpl_dev_life_a4(amount="100,000.00", premium="5,000.00")
    c_dev1_new = _tpl_dev_life_a4(amount="120,000.00", premium="6,000.00")
    save_synthetic_pair(
        pair_id="CTL-DEV-001",
        tier="controlled",
        split="dev",
        template_family_id="TPL-DEV-LIFE-A4",
        source_lineage_id="LIN-CTL-DEV-001",
        scenario_tags=["modify_amount"],
        old_bytes=c_dev1_old,
        new_bytes=c_dev1_new,
        process_desc="Modified basic sum insured (100,000.00 -> 120,000.00) and initial premium (5,000.00 -> 6,000.00) on Page 1.",
        expected_verdict="HAS_DIFFERENCES",
        comparison_scope="content_and_visual",
        page_mapping=_page_map_1to1(3),
        differences=[
            _diff_item(
                "D-001", 1, 1, "amount", "critical",
                "100,000.00元", "120,000.00元",
                _find_text_bbox(c_dev1_old, 1, "100,000.00"),
                _find_text_bbox(c_dev1_new, 1, "120,000.00"),
                summary="Basic sum insured changed from 100,000.00 to 120,000.00.",
            ),
            _diff_item(
                "D-002", 1, 1, "amount", "critical",
                "5,000.00元", "6,000.00元",
                _find_text_bbox(c_dev1_old, 1, "5,000.00"),
                _find_text_bbox(c_dev1_new, 1, "6,000.00"),
                summary="Initial premium changed from 5,000.00 to 6,000.00.",
            ),
        ],
    )

    c_dev2_old = _tpl_dev_life_a4(eff_date="2026-03-01")
    c_dev2_new = _tpl_dev_life_a4(eff_date="2026-04-01")
    save_synthetic_pair(
        pair_id="CTL-DEV-002",
        tier="controlled",
        split="dev",
        template_family_id="TPL-DEV-LIFE-A4",
        source_lineage_id="LIN-CTL-DEV-002",
        scenario_tags=["modify_date"],
        old_bytes=c_dev2_old,
        new_bytes=c_dev2_new,
        process_desc="Modified contract effective date (2026-03-01 -> 2026-04-01) on Page 1.",
        expected_verdict="HAS_DIFFERENCES",
        comparison_scope="content_and_visual",
        page_mapping=_page_map_1to1(3),
        differences=[
            _diff_item(
                "D-001", 1, 1, "date", "critical",
                "2026-03-01", "2026-04-01",
                _find_text_bbox(c_dev2_old, 1, "2026-03-01"),
                _find_text_bbox(c_dev2_new, 1, "2026-04-01"),
                summary="Effective date changed from 2026-03-01 to 2026-04-01.",
            )
        ],
    )

    c_dev3_old = _tpl_dev_health_2col(clause_wait="等待期90日")
    c_dev3_new = _tpl_dev_health_2col(clause_wait="等待期180日")
    save_synthetic_pair(
        pair_id="CTL-DEV-003",
        tier="controlled",
        split="dev",
        template_family_id="TPL-DEV-HEALTH-2COL",
        source_lineage_id="LIN-CTL-DEV-003",
        scenario_tags=["replace_text"],
        old_bytes=c_dev3_old,
        new_bytes=c_dev3_new,
        process_desc="Replaced waiting period clause text in right column of two-column Page 2.",
        expected_verdict="HAS_DIFFERENCES",
        comparison_scope="content_and_visual",
        page_mapping=_page_map_1to1(4),
        differences=[
            _diff_item(
                "D-001", 2, 2, "text_replace", "critical",
                "第五条 右栏疾病等待期90日内不承担责任。", "第五条 右栏疾病等待期180日内不承担责任。",
                _find_text_bbox(c_dev3_old, 2, "等待期90日"),
                _find_text_bbox(c_dev3_new, 2, "等待期180日"),
                summary="Right-column waiting period changed from 90 days to 180 days.",
            )
        ],
    )

    c_dev4_old = _tpl_dev_life_a4(year3_cash="25,600.00")
    c_dev4_new = _tpl_dev_life_a4(year3_cash="21,600.00")
    save_synthetic_pair(
        pair_id="CTL-DEV-004",
        tier="controlled",
        split="dev",
        template_family_id="TPL-DEV-LIFE-A4",
        source_lineage_id="LIN-CTL-DEV-004",
        scenario_tags=["modify_table_cell"],
        old_bytes=c_dev4_old,
        new_bytes=c_dev4_new,
        process_desc="Modified Year 3 cash value table cell (25,600.00 -> 21,600.00) on Page 2.",
        expected_verdict="HAS_DIFFERENCES",
        comparison_scope="content_and_visual",
        page_mapping=_page_map_1to1(3),
        differences=[
            _diff_item(
                "D-001", 2, 2, "table_cell", "critical",
                "25,600.00", "21,600.00",
                _find_text_bbox(c_dev4_old, 2, "25,600.00"),
                _find_text_bbox(c_dev4_new, 2, "21,600.00"),
                related_object_type="table_cell",
                summary="Year 3 cash value table cell changed from 25,600.00 to 21,600.00.",
            )
        ],
    )

    c_dev5_old = _tpl_dev_life_a4(swap_table_order=False)
    c_dev5_new = _tpl_dev_life_a4(swap_table_order=True)
    save_synthetic_pair(
        pair_id="CTL-DEV-005",
        tier="controlled",
        split="dev",
        template_family_id="TPL-DEV-LIFE-A4",
        source_lineage_id="LIN-CTL-DEV-005",
        scenario_tags=["change_row_col_order"],
        old_bytes=c_dev5_old,
        new_bytes=c_dev5_new,
        process_desc="Swapped cash-value table column order and row order while keeping all year->value pairs identical.",
        expected_verdict="NEEDS_REVIEW",
        comparison_scope="content_and_visual",
        page_mapping=_page_map_1to1(3),
        differences=[
            _diff_item(
                "D-001", 2, 2, "table_row_col_order", "minor",
                "cols=[保单年度,现金价值], rows=[1,2,3]", "cols=[现金价值,保单年度], rows=[2,1,3]",
                _bbox_dict(60, 110, 390, 222, 595, 842),
                _bbox_dict(60, 110, 390, 222, 595, 842),
                is_material=False,
                related_object_type="table",
                summary="Table row and column ordering changed without altering year->value mappings.",
            )
        ],
    )

    c_dev6_old = _tpl_dev_health_2col(alt_qr_diagram=False)
    c_dev6_new = _tpl_dev_health_2col(alt_qr_diagram=True)
    save_synthetic_pair(
        pair_id="CTL-DEV-006",
        tier="controlled",
        split="dev",
        template_family_id="TPL-DEV-HEALTH-2COL",
        source_lineage_id="LIN-CTL-DEV-006",
        scenario_tags=["replace_image"],
        old_bytes=c_dev6_old,
        new_bytes=c_dev6_new,
        process_desc="Replaced embedded diagram image (blue -> red) and QR verification URL payload on Page 3.",
        expected_verdict="HAS_DIFFERENCES",
        comparison_scope="content_and_visual",
        page_mapping=_page_map_1to1(4),
        differences=[
            _diff_item(
                "D-001", 3, 3, "image_content", "major",
                "diagram_variant_0", "diagram_variant_1",
                _bbox_dict(60, 110, 220, 270, 595, 842),
                _bbox_dict(60, 110, 220, 270, 595, 842),
                related_object_type="image_xobject",
                summary="Embedded benefit diagram image replaced on Page 3.",
            ),
            _diff_item(
                "D-002", 3, 3, "qr_barcode", "critical",
                "https://verify.ruizhong.test/pol/880902006", "https://verify.ruizhong.test/pol/alt-999",
                _bbox_dict(300, 110, 420, 230, 595, 842),
                _bbox_dict(300, 110, 420, 230, 595, 842),
                related_object_type="qr_code",
                summary="Embedded QR code payload changed on Page 3.",
            ),
        ],
    )

    c_dev7_old = _tpl_dev_health_2col(delete_p3=False, insert_rider_p5=False)
    c_dev7_new = _tpl_dev_health_2col(delete_p3=True, insert_rider_p5=True)
    save_synthetic_pair(
        pair_id="CTL-DEV-007",
        tier="controlled",
        split="dev",
        template_family_id="TPL-DEV-HEALTH-2COL",
        source_lineage_id="LIN-CTL-DEV-007",
        scenario_tags=["insert_delete_page"],
        old_bytes=c_dev7_old,
        new_bytes=c_dev7_new,
        process_desc="Deleted old Page 3 (diagram/QR) and inserted new Page 4 (hospitalization rider notice).",
        expected_verdict="HAS_DIFFERENCES",
        comparison_scope="content_and_visual",
        page_mapping=[
            {"relation_id": "PM-001", "relation_type": "one_to_one", "old_pages": [1], "new_pages": [1], "old_page": 1, "new_page": 1, "annotation_status": "confirmed", "notes": "Cover page"},
            {"relation_id": "PM-002", "relation_type": "one_to_one", "old_pages": [2], "new_pages": [2], "old_page": 2, "new_page": 2, "annotation_status": "confirmed", "notes": "2-column clause page"},
            {"relation_id": "PM-003", "relation_type": "deleted", "old_pages": [3], "new_pages": [], "old_page": 3, "new_page": None, "annotation_status": "confirmed", "notes": "Deleted old Page 3"},
            {"relation_id": "PM-004", "relation_type": "one_to_one", "old_pages": [4], "new_pages": [3], "old_page": 4, "new_page": 3, "annotation_status": "confirmed", "notes": "Old P4 aligns to New P3"},
            {"relation_id": "PM-005", "relation_type": "inserted", "old_pages": [], "new_pages": [4], "old_page": None, "new_page": 4, "annotation_status": "confirmed", "notes": "Inserted rider notice at New P4"},
        ],
        differences=[
            _diff_item(
                "D-001", 3, None, "page_deleted", "critical",
                "第三部分 保障示意图与验真二维码", "",
                _bbox_dict(0, 0, 595, 842, 595, 842), None,
                related_object_type="page",
                summary="Old Page 3 was deleted in new PDF.",
            ),
            _diff_item(
                "D-002", None, 4, "page_inserted", "critical",
                "", "新增附加住院津贴特约页面",
                None, _bbox_dict(0, 0, 595, 842, 595, 842),
                related_object_type="page",
                summary="New Page 4 rider notice was inserted in new PDF.",
            ),
        ],
    )

    c_dev8_old = _tpl_dev_form_a4(pay_account="6222020000112233", auto_renewal="YES")
    c_dev8_new = _tpl_dev_form_a4(pay_account="6222020000998877", auto_renewal="NO")
    save_synthetic_pair(
        pair_id="CTL-DEV-008",
        tier="controlled",
        split="dev",
        template_family_id="TPL-DEV-FORM-A4",
        source_lineage_id="LIN-CTL-DEV-008",
        scenario_tags=["modify_form_field"],
        old_bytes=c_dev8_old,
        new_bytes=c_dev8_new,
        process_desc="Modified interactive AcroForm widget values PayAccount and AutoRenewal on Page 1.",
        expected_verdict="HAS_DIFFERENCES",
        comparison_scope="both",
        page_mapping=_page_map_1to1(2),
        differences=[
            _diff_item(
                "D-001", 1, 1, "acroform_field", "critical",
                "PayAccount=6222020000112233", "PayAccount=6222020000998877",
                _bbox_dict(160, 130, 360, 154, 595, 842),
                _bbox_dict(160, 130, 360, 154, 595, 842),
                related_object_type="acroform_field",
                summary="AcroForm PayAccount value changed.",
            ),
            _diff_item(
                "D-002", 1, 1, "acroform_field", "major",
                "AutoRenewal=YES", "AutoRenewal=NO",
                _bbox_dict(160, 180, 260, 204, 595, 842),
                _bbox_dict(160, 180, 260, 204, 595, 842),
                related_object_type="acroform_field",
                summary="AcroForm AutoRenewal value changed from YES to NO.",
            ),
        ],
    )

    legacy_sample_path = repo_root / "backend" / "tests" / "fixtures" / "pdf_compare_corpus" / "desensitized_policy_sample.pdf"
    legacy_sha = sha256_file(legacy_sample_path)
    legacy_pages = _page_count(legacy_sample_path.read_bytes())
    records.append(
        _build_record(
            pair_id="CTL-DEV-LEGACY-SAMPLE",
            tier="controlled",
            split="dev",
            template_family_id="TPL-DEV-LEGACY-FIXTURE",
            source_lineage_id="LIN-CTL-DEV-LEGACY",
            scenario_tags=["zero_diff_self"],
            old_rel_path=legacy_sample_path.relative_to(repo_root).as_posix(),
            new_rel_path=legacy_sample_path.relative_to(repo_root).as_posix(),
            old_sha=legacy_sha,
            new_sha=legacy_sha,
            old_pages=legacy_pages,
            new_pages=legacy_pages,
            external_gitignored=False,
            source_type="existing_repo_desensitized_fixture",
            desensitization_status="desensitized_synthetic",
            process_desc="Self-comparison baseline on existing repository fixture desensitized_policy_sample.pdf.",
            expected_verdict="CONSISTENT",
            comparison_scope="both",
            page_mapping=_page_map_1to1(legacy_pages),
            differences=[],
            qc=_qc_block(),
        )
    )

    # --- Controlled / val (7) ---
    c_val0_old = _tpl_val_annuity_b5l(compress=True)
    c_val0_new = _tpl_val_annuity_b5l(compress=False)
    save_synthetic_pair(
        pair_id="CTL-VAL-000",
        tier="controlled",
        split="val",
        template_family_id="TPL-VAL-ANNUITY-B5L",
        source_lineage_id="LIN-CTL-VAL-000",
        scenario_tags=["zero_diff_recompression"],
        old_bytes=c_val0_old,
        new_bytes=c_val0_new,
        process_desc="Identical B5-landscape 3-page annuity policy saved with deflate=True vs deflate=False.",
        expected_verdict="CONSISTENT",
        comparison_scope="content_and_visual",
        page_mapping=_page_map_1to1(3),
        differences=[],
    )

    c_val1_old = _tpl_val_annuity_b5l(policy_no="8809110001", annuity_amt="18,000.00")
    c_val1_new = _tpl_val_annuity_b5l(policy_no="8809110099", annuity_amt="15,000.00")
    save_synthetic_pair(
        pair_id="CTL-VAL-001",
        tier="controlled",
        split="val",
        template_family_id="TPL-VAL-ANNUITY-B5L",
        source_lineage_id="LIN-CTL-VAL-001",
        scenario_tags=["modify_amount"],
        old_bytes=c_val1_old,
        new_bytes=c_val1_new,
        process_desc="Modified policy ID (8809110001 -> 8809110099) on P1 and annual annuity payout (18,000.00 -> 15,000.00) on P1 & P2.",
        expected_verdict="HAS_DIFFERENCES",
        comparison_scope="content_and_visual",
        page_mapping=_page_map_1to1(3),
        differences=[
            _diff_item(
                "D-001", 1, 1, "identifier", "critical",
                "8809110001", "8809110099",
                _find_text_bbox(c_val1_old, 1, "8809110001"),
                _find_text_bbox(c_val1_new, 1, "8809110099"),
                summary="Policy number modified on Page 1.",
            ),
            _diff_item(
                "D-002", 1, 1, "amount", "critical",
                "18,000.00元", "15,000.00元",
                _find_text_bbox(c_val1_old, 1, "18,000.00"),
                _find_text_bbox(c_val1_new, 1, "15,000.00"),
                summary="Annual annuity payout modified on Page 1.",
            ),
            _diff_item(
                "D-003", 2, 2, "table_cell", "critical",
                "18,000.00", "15,000.00",
                _find_text_bbox(c_val1_old, 2, "18,000.00"),
                _find_text_bbox(c_val1_new, 2, "15,000.00"),
                related_object_type="table_cell",
                summary="Annuity schedule Year 1 survival annuity cell changed from 18,000.00 to 15,000.00 on Page 2.",
            ),
        ],
    )

    c_val2_old = _tpl_val_group_a4(exclusion_has_not=True)
    c_val2_new = _tpl_val_group_a4(exclusion_has_not=False)
    save_synthetic_pair(
        pair_id="CTL-VAL-002",
        tier="controlled",
        split="val",
        template_family_id="TPL-VAL-GROUP-A4",
        source_lineage_id="LIN-CTL-VAL-002",
        scenario_tags=["delete_char"],
        old_bytes=c_val2_old,
        new_bytes=c_val2_new,
        process_desc="Deleted single negation character '不' in exclusion clause on Page 1, inverting legal liability.",
        expected_verdict="HAS_DIFFERENCES",
        comparison_scope="content_and_visual",
        page_mapping=_page_map_1to1(4),
        differences=[
            _diff_item(
                "D-001", 1, 1, "clause_critical", "critical",
                "责任免除：因酒后驾驶导致事故本公司不承担保险责任。",
                "责任免除：因酒后驾驶导致事故本公司承担保险责任。",
                _find_text_bbox(c_val2_old, 1, "不承担保险责任"),
                _find_text_bbox(c_val2_new, 1, "本公司承担保险责任"),
                summary="Single negation character '不' deleted in exclusion clause.",
            )
        ],
    )

    c_val3_old = _tpl_val_group_a4(benefit_limit="50,000.00")
    c_val3_new = _tpl_val_group_a4(benefit_limit="30,000.00")
    save_synthetic_pair(
        pair_id="CTL-VAL-003",
        tier="controlled",
        split="val",
        template_family_id="TPL-VAL-GROUP-A4",
        source_lineage_id="LIN-CTL-VAL-003",
        scenario_tags=["modify_table_cell"],
        old_bytes=c_val3_old,
        new_bytes=c_val3_new,
        process_desc="Modified keyless group medical table limit cell (50,000.00 -> 30,000.00) on Page 1.",
        expected_verdict="HAS_DIFFERENCES",
        comparison_scope="content_and_visual",
        page_mapping=_page_map_1to1(4),
        differences=[
            _diff_item(
                "D-001", 1, 1, "table_cell", "critical",
                "50,000.00", "30,000.00",
                _find_text_bbox(c_val3_old, 1, "50,000.00"),
                _find_text_bbox(c_val3_new, 1, "30,000.00"),
                related_object_type="table_cell",
                summary="Keyless group benefit table cell changed from 50,000.00 to 30,000.00.",
            )
        ],
    )

    c_val4_old = _tpl_val_annuity_b5l(endorse_dy=0.0)
    c_val4_new = _tpl_val_annuity_b5l(endorse_dy=38.0)
    save_synthetic_pair(
        pair_id="CTL-VAL-004",
        tier="controlled",
        split="val",
        template_family_id="TPL-VAL-ANNUITY-B5L",
        source_lineage_id="LIN-CTL-VAL-004",
        scenario_tags=["move_text_block"],
        old_bytes=c_val4_old,
        new_bytes=c_val4_new,
        process_desc="Moved special endorsement paragraph down by +38pt on Page 1 with identical text.",
        expected_verdict="NEEDS_REVIEW",
        comparison_scope="content_and_visual",
        page_mapping=_page_map_1to1(3),
        differences=[
            _diff_item(
                "D-001", 1, 1, "layout_shift", "minor",
                "y0≈164pt: 特别约定", "y0≈202pt (+38pt): 特别约定",
                _find_text_bbox(c_val4_old, 1, "特别约定"),
                _find_text_bbox(c_val4_new, 1, "特别约定"),
                is_material=False,
                summary="Special endorsement block shifted vertically by +38pt without text change.",
            )
        ],
    )

    c_val5_old = _tpl_val_group_a4(split_merge_variant=False)
    c_val5_new = _tpl_val_group_a4(split_merge_variant=True)
    save_synthetic_pair(
        pair_id="CTL-VAL-005",
        tier="controlled",
        split="val",
        template_family_id="TPL-VAL-GROUP-A4",
        source_lineage_id="LIN-CTL-VAL-005",
        scenario_tags=["split_merge_page"],
        old_bytes=c_val5_old,
        new_bytes=c_val5_new,
        process_desc="Old Page 2 split into New Pages 2+3 (1:2), and Old Pages 3+4 merged into New Page 4 (2:1).",
        expected_verdict="NEEDS_REVIEW",
        comparison_scope="content_and_visual",
        page_mapping=[
            {"relation_id": "PM-001", "relation_type": "one_to_one", "old_pages": [1], "new_pages": [1], "old_page": 1, "new_page": 1, "annotation_status": "confirmed", "notes": "Identical Page 1"},
            {"relation_id": "PM-002", "relation_type": "split_1_to_2", "old_pages": [2], "new_pages": [2, 3], "old_page": 2, "new_page": 2, "annotation_status": "confirmed", "notes": "Old P2 split across New P2 and P3"},
            {"relation_id": "PM-003", "relation_type": "merge_2_to_1", "old_pages": [3, 4], "new_pages": [4], "old_page": 3, "new_page": 4, "annotation_status": "confirmed", "notes": "Old P3 and P4 merged into New P4"},
        ],
        differences=[
            _diff_item(
                "D-001", 2, 2, "page_split", "minor",
                "old_page=2", "new_pages=[2,3]",
                _bbox_dict(0, 0, 595, 842, 595, 842), _bbox_dict(0, 0, 595, 842, 595, 842),
                is_material=False, related_object_type="page",
                summary="Old Page 2 split into New Pages 2 and 3 with preserved text stream.",
            ),
            _diff_item(
                "D-002", 3, 4, "page_merged", "minor",
                "old_pages=[3,4]", "new_page=4",
                _bbox_dict(0, 0, 595, 842, 595, 842), _bbox_dict(0, 0, 595, 842, 595, 842),
                is_material=False, related_object_type="page",
                summary="Old Pages 3 and 4 merged into New Page 4 with preserved text stream.",
            ),
        ],
    )

    c_val6_old = _tpl_val_endorse_a4(uri="https://verify.ruizhong.test/v1", csv_payload=b"year,cash_value\n1,12000\n2,24000\n", add_review_annot=False)
    c_val6_new = _tpl_val_endorse_a4(uri="https://phish-verify.invalid/v1", csv_payload=b"year,cash_value\n1,99999\n2,24000\n", add_review_annot=True)
    save_synthetic_pair(
        pair_id="CTL-VAL-006",
        tier="controlled",
        split="val",
        template_family_id="TPL-VAL-ENDORSE-A4",
        source_lineage_id="LIN-CTL-VAL-006",
        scenario_tags=["modify_link_attachment"],
        old_bytes=c_val6_old,
        new_bytes=c_val6_new,
        process_desc="Changed hyperlink URI target, altered embedded rate_table.csv payload, and added a text annotation on Page 1.",
        expected_verdict="HAS_DIFFERENCES",
        comparison_scope="pdf_object_and_integrity",
        page_mapping=_page_map_1to1(1),
        differences=[
            _diff_item(
                "D-001", 1, 1, "hyperlink", "critical",
                "https://verify.ruizhong.test/v1", "https://phish-verify.invalid/v1",
                _bbox_dict(145, 132, 320, 152, 595, 842),
                _bbox_dict(145, 132, 320, 152, 595, 842),
                is_visible=False, related_object_type="link",
                summary="Hyperlink URI changed to untrusted target.",
            ),
            _diff_item(
                "D-002", None, None, "attachment", "critical",
                "rate_table.csv (1,12000)", "rate_table.csv (1,99999)",
                None, None,
                is_visible=False, related_object_type="embedded_file",
                summary="Embedded attachment rate_table.csv content modified.",
            ),
            _diff_item(
                "D-003", None, 1, "annotation", "minor",
                "", "核保批注：已核实受益人比例",
                None, _bbox_dict(410, 175, 445, 210, 595, 842),
                is_material=False, related_object_type="annotation",
                summary="Added text annotation on Page 1.",
            ),
        ],
    )

    # --- Controlled / blind_test (7) ---
    c_bld0_old = _tpl_blind_ci_letter()
    c_bld0_new = _tpl_blind_ci_letter()
    save_synthetic_pair(
        pair_id="CTL-BLIND-000",
        tier="controlled",
        split="blind_test",
        template_family_id="TPL-BLIND-CI-LETTER",
        source_lineage_id="LIN-CTL-BLIND-000",
        scenario_tags=["zero_diff_recompression"],
        old_bytes=c_bld0_old,
        new_bytes=c_bld0_new,
        process_desc="Identical Letter-size 3-page critical illness policy baseline.",
        expected_verdict="CONSISTENT",
        comparison_scope="content_and_visual",
        page_mapping=_page_map_1to1(3),
        differences=[],
    )

    c_bld1_old = _tpl_blind_ci_letter(ci_amount="500,000.00", id_no="110101198805051234")
    c_bld1_new = _tpl_blind_ci_letter(ci_amount="300,000.00", id_no="110101198805051239")
    save_synthetic_pair(
        pair_id="CTL-BLIND-001",
        tier="controlled",
        split="blind_test",
        template_family_id="TPL-BLIND-CI-LETTER",
        source_lineage_id="LIN-CTL-BLIND-001",
        scenario_tags=["modify_amount"],
        old_bytes=c_bld1_old,
        new_bytes=c_bld1_new,
        process_desc="Modified critical illness sum insured (500,000.00 -> 300,000.00) and ID last digit on Letter Page 1.",
        expected_verdict="HAS_DIFFERENCES",
        comparison_scope="content_and_visual",
        page_mapping=_page_map_1to1(3),
        differences=[
            _diff_item(
                "D-001", 1, 1, "identifier", "critical",
                "110101198805051234", "110101198805051239",
                _find_text_bbox(c_bld1_old, 1, "110101198805051234"),
                _find_text_bbox(c_bld1_new, 1, "110101198805051239"),
                summary="ID card number modified on Page 1.",
            ),
            _diff_item(
                "D-002", 1, 1, "amount", "critical",
                "500,000.00元", "300,000.00元",
                _find_text_bbox(c_bld1_old, 1, "500,000.00"),
                _find_text_bbox(c_bld1_new, 1, "300,000.00"),
                summary="Critical illness sum insured modified from 500,000.00 to 300,000.00.",
            ),
        ],
    )

    c_bld2_old = _tpl_blind_ci_letter(eff_date="2026-06-15", wait_clause="本合同重大疾病等待期为90日。")
    c_bld2_new = _tpl_blind_ci_letter(eff_date="2026-07-15", wait_clause="本合同重大疾病等待期为180日。")
    save_synthetic_pair(
        pair_id="CTL-BLIND-002",
        tier="controlled",
        split="blind_test",
        template_family_id="TPL-BLIND-CI-LETTER",
        source_lineage_id="LIN-CTL-BLIND-002",
        scenario_tags=["modify_date", "replace_text"],
        old_bytes=c_bld2_old,
        new_bytes=c_bld2_new,
        process_desc="Modified effective date (2026-06-15 -> 2026-07-15) and waiting period clause on Page 1.",
        expected_verdict="HAS_DIFFERENCES",
        comparison_scope="content_and_visual",
        page_mapping=_page_map_1to1(3),
        differences=[
            _diff_item(
                "D-001", 1, 1, "date", "critical",
                "2026-06-15", "2026-07-15",
                _find_text_bbox(c_bld2_old, 1, "2026-06-15"),
                _find_text_bbox(c_bld2_new, 1, "2026-07-15"),
                summary="Effective date changed from 2026-06-15 to 2026-07-15.",
            ),
            _diff_item(
                "D-002", 1, 1, "text_replace", "critical",
                "本合同重大疾病等待期为90日。", "本合同重大疾病等待期为180日。",
                _find_text_bbox(c_bld2_old, 1, "90日"),
                _find_text_bbox(c_bld2_new, 1, "180日"),
                summary="Waiting period clause changed from 90 days to 180 days.",
            ),
        ],
    )

    c_bld3_old = _tpl_blind_pension_a4(
        p1_rows=[["1", "10,000.00"], ["2", "20,000.00"], ["3", "30,000.00"]],
        p2_rows=[["4", "40,000.00"], ["5", "50,000.00"], ["6", "60,000.00"]],
    )
    c_bld3_new = _tpl_blind_pension_a4(
        p1_rows=[["1", "10,000.00"], ["2", "20,000.00"], ["3", "30,000.00"], ["4", "48,000.00"]],
        p2_rows=[["5", "50,000.00"], ["6", "60,000.00"]],
    )
    save_synthetic_pair(
        pair_id="CTL-BLIND-003",
        tier="controlled",
        split="blind_test",
        template_family_id="TPL-BLIND-PENSION-A4",
        source_lineage_id="LIN-CTL-BLIND-003",
        scenario_tags=["modify_table_cell"],
        old_bytes=c_bld3_old,
        new_bytes=c_bld3_new,
        process_desc="Cross-page continuation table (3+3 vs 4+2 rows) where Year 4 shifted from P2 to P1 and value changed 40,000.00 -> 48,000.00.",
        expected_verdict="HAS_DIFFERENCES",
        comparison_scope="content_and_visual",
        page_mapping=_page_map_1to1(4),
        differences=[
            _diff_item(
                "D-001", 2, 1, "table_cell", "critical",
                "40,000.00", "48,000.00",
                _find_text_bbox(c_bld3_old, 2, "40,000.00"),
                _find_text_bbox(c_bld3_new, 1, "48,000.00"),
                related_object_type="table_cell",
                summary="Year 4 cash value changed from 40,000.00 (old P2) to 48,000.00 (new P1).",
            )
        ],
    )

    c_bld4_old = _tpl_blind_pension_a4(
        p1_rows=[["1", "10,000.00"], ["2", "20,000.00"]],
        p2_rows=[["3", "30,000.00"], ["4", "40,000.00"]],
        alt_seal=False,
    )
    c_bld4_new = _tpl_blind_pension_a4(
        p1_rows=[["1", "10,000.00"], ["2", "20,000.00"]],
        p2_rows=[["3", "30,000.00"], ["4", "40,000.00"]],
        alt_seal=True,
    )
    save_synthetic_pair(
        pair_id="CTL-BLIND-004",
        tier="controlled",
        split="blind_test",
        template_family_id="TPL-BLIND-PENSION-A4",
        source_lineage_id="LIN-CTL-BLIND-004",
        scenario_tags=["modify_seal"],
        old_bytes=c_bld4_old,
        new_bytes=c_bld4_new,
        process_desc="Modified company red seal emblem and registration digits on Page 2.",
        expected_verdict="HAS_DIFFERENCES",
        comparison_scope="content_and_visual",
        page_mapping=_page_map_1to1(4),
        differences=[
            _diff_item(
                "D-001", 2, 2, "seal_stamp", "critical",
                "seal_310101_star", "seal_310888_square",
                _bbox_dict(380, 520, 490, 630, 595, 842),
                _bbox_dict(380, 520, 490, 630, 595, 842),
                related_object_type="seal_stamp",
                summary="Red company seal emblem and code modified on Page 2.",
            )
        ],
    )

    c_bld5_old = _tpl_blind_pension_a4(
        p1_rows=[["1", "10,000.00"], ["2", "20,000.00"]],
        p2_rows=[["3", "30,000.00"], ["4", "40,000.00"]],
        rotate_p2=0,
        resize_p3_trim=False,
    )
    c_bld5_new = _tpl_blind_pension_a4(
        p1_rows=[["1", "10,000.00"], ["2", "20,000.00"]],
        p2_rows=[["3", "30,000.00"], ["4", "40,000.00"]],
        rotate_p2=90,
        resize_p3_trim=True,
    )
    save_synthetic_pair(
        pair_id="CTL-BLIND-005",
        tier="controlled",
        split="blind_test",
        template_family_id="TPL-BLIND-PENSION-A4",
        source_lineage_id="LIN-CTL-BLIND-005",
        scenario_tags=["change_page_size_rotation"],
        old_bytes=c_bld5_old,
        new_bytes=c_bld5_new,
        process_desc="Rotated Page 2 by 90 degrees and changed Page 3 MediaBox/TrimBox geometry.",
        expected_verdict="NEEDS_REVIEW",
        comparison_scope="both",
        page_mapping=_page_map_1to1(4),
        differences=[
            _diff_item(
                "D-001", 2, 2, "page_geometry", "major",
                "rotation=0, size=595x842", "rotation=90, size=842x595",
                _bbox_dict(0, 0, 595, 842, 595, 842),
                _bbox_dict(0, 0, 842, 595, 842, 595),
                is_material=False, related_object_type="page_box",
                summary="Page 2 rotated by 90 degrees.",
            ),
            _diff_item(
                "D-002", 3, 3, "page_geometry", "minor",
                "MediaBox=595x842, TrimBox=595x842", "MediaBox=620x860, TrimBox=[18,18,602,842]",
                _bbox_dict(0, 0, 595, 842, 595, 842),
                _bbox_dict(0, 0, 620, 860, 620, 860),
                is_material=False, related_object_type="page_box",
                summary="Page 3 MediaBox and TrimBox geometry changed.",
            ),
        ],
    )

    c_bld6_old = _tpl_blind_sig_a4(draft_layer_on=False, with_signature=True)
    c_bld6_new = _tpl_blind_sig_a4(draft_layer_on=True, with_signature=False)
    save_synthetic_pair(
        pair_id="CTL-BLIND-006",
        tier="controlled",
        split="blind_test",
        template_family_id="TPL-BLIND-SIG-A4",
        source_lineage_id="LIN-CTL-BLIND-006",
        scenario_tags=["modify_layer_signature"],
        old_bytes=c_bld6_old,
        new_bytes=c_bld6_new,
        process_desc="Enabled OCG VoidDraftStamp layer and stripped detached PKCS#7 RSA digital signature in new PDF.",
        expected_verdict="HAS_DIFFERENCES",
        comparison_scope="both",
        page_mapping=_page_map_1to1(1),
        differences=[
            _diff_item(
                "D-001", 1, 1, "ocg_layer", "major",
                "VoidDraftStamp:on=False", "VoidDraftStamp:on=True",
                _bbox_dict(180, 355, 430, 395, 595, 842),
                _bbox_dict(180, 355, 430, 395, 595, 842),
                related_object_type="ocg_layer",
                summary="Optional Content Group VoidDraftStamp switched from OFF to ON.",
            ),
            _diff_item(
                "D-002", 1, 1, "digital_signature", "critical",
                "InsurerDigitalSeal:present_valid_rsa_pkcs7", "InsurerDigitalSeal:missing",
                _bbox_dict(390, 660, 510, 760, 595, 842),
                None,
                is_visible=False, related_object_type="digital_signature",
                summary="Detached PKCS#7 digital signature missing in new PDF.",
            ),
        ],
    )

    # ==================== B. ADVERSARIAL DATASET (13 PAIRS) ====================

    # --- Adversarial / dev (4) ---
    a_dev1_old = _tpl_dev_life_a4(borderless_transposed_table=False)
    a_dev1_new = _tpl_dev_life_a4(borderless_transposed_table=True)
    save_synthetic_pair(
        pair_id="ADV-DEV-001",
        tier="adversarial",
        split="dev",
        template_family_id="TPL-DEV-LIFE-A4",
        source_lineage_id="LIN-ADV-DEV-001",
        scenario_tags=["adv_same_text_table_rel_changed"],
        old_bytes=a_dev1_old,
        new_bytes=a_dev1_new,
        process_desc="Same token bag on Page 1, but new.pdf drops table borders and swaps 10,000.00 / 50,000.00 between benefit rows.",
        expected_verdict="HAS_DIFFERENCES",
        comparison_scope="content_and_visual",
        page_mapping=_page_map_1to1(3),
        differences=[
            _diff_item(
                "D-001", 1, 1, "table_cell", "critical",
                "住院医疗费用=10,000.00", "住院医疗费用=50,000.00",
                _find_text_bbox(a_dev1_old, 1, "10,000.00"),
                _find_text_bbox(a_dev1_new, 1, "50,000.00"),
                related_object_type="table_cell",
                summary="Benefit amount swapped across rows despite identical page word multiset.",
            ),
            _diff_item(
                "D-002", 1, 1, "table_cell", "critical",
                "重疾定额给付=50,000.00", "重疾定额给付=10,000.00",
                _find_text_bbox(a_dev1_old, 1, "50,000.00"),
                _find_text_bbox(a_dev1_new, 1, "10,000.00"),
                related_object_type="table_cell",
                summary="Critical illness benefit amount swapped despite identical page word multiset.",
            ),
        ],
    )

    a_dev2_old = _tpl_dev_form_a4(hidden_code="INTERNAL_RATE_CODE=A01")
    a_dev2_new = _tpl_dev_form_a4(hidden_code="INTERNAL_RATE_CODE=B99")
    save_synthetic_pair(
        pair_id="ADV-DEV-002",
        tier="adversarial",
        split="dev",
        template_family_id="TPL-DEV-FORM-A4",
        source_lineage_id="LIN-ADV-DEV-002",
        scenario_tags=["adv_hidden_text_layer"],
        old_bytes=a_dev2_old,
        new_bytes=a_dev2_new,
        process_desc="Visible rendered pixels are identical; invisible render_mode=3 text layer modified on Page 1.",
        expected_verdict="HAS_DIFFERENCES",
        comparison_scope="content_and_visual",
        page_mapping=_page_map_1to1(2),
        differences=[
            _diff_item(
                "D-001", 1, 1, "hidden_text_layer", "major",
                "INTERNAL_RATE_CODE=A01", "INTERNAL_RATE_CODE=B99",
                _find_text_bbox(a_dev2_old, 1, "INTERNAL_RATE_CODE=A01"),
                _find_text_bbox(a_dev2_new, 1, "INTERNAL_RATE_CODE=B99"),
                is_visible=False, related_object_type="text_run",
                summary="Invisible render_mode=3 text layer changed while rendered pixels remained unchanged.",
            )
        ],
    )

    a_dev3_old = _tpl_dev_health_2col(extra_pages=4, insert_two_notices_after_p1=False, mutate_p6_amount="80,000.00")
    a_dev3_new = _tpl_dev_health_2col(extra_pages=4, insert_two_notices_after_p1=True, mutate_p6_amount="40,000.00")
    a_dev3_pm = [
        {"relation_id": "PM-001", "relation_type": "one_to_one", "old_pages": [1], "new_pages": [1], "old_page": 1, "new_page": 1, "annotation_status": "confirmed", "notes": "Cover page"},
        {"relation_id": "PM-002", "relation_type": "inserted", "old_pages": [], "new_pages": [2], "old_page": None, "new_page": 2, "annotation_status": "confirmed", "notes": "Inserted notice 1"},
        {"relation_id": "PM-003", "relation_type": "inserted", "old_pages": [], "new_pages": [3], "old_page": None, "new_page": 3, "annotation_status": "confirmed", "notes": "Inserted notice 2"},
    ]
    for k in range(2, 9):
        a_dev3_pm.append(
            {
                "relation_id": f"PM-{k + 2:03d}",
                "relation_type": "one_to_one",
                "old_pages": [k],
                "new_pages": [k + 2],
                "old_page": k,
                "new_page": k + 2,
                "annotation_status": "confirmed",
                "notes": f"Shifted by +2 pages after insertion (old P{k} -> new P{k + 2})",
            }
        )
    save_synthetic_pair(
        pair_id="ADV-DEV-003",
        tier="adversarial",
        split="dev",
        template_family_id="TPL-DEV-HEALTH-2COL",
        source_lineage_id="LIN-ADV-DEV-003",
        scenario_tags=["adv_page_insert_cascade_mismatch"],
        old_bytes=a_dev3_old,
        new_bytes=a_dev3_new,
        process_desc="Inserted 2 notice pages after P1 in an 8-page policy with highly similar clause pages and an amount change on old P6 -> new P8.",
        expected_verdict="HAS_DIFFERENCES",
        comparison_scope="content_and_visual",
        page_mapping=a_dev3_pm,
        differences=[
            _diff_item("D-001", None, 2, "page_inserted", "major", "", "新增投保告知附页 1", None, _bbox_dict(0, 0, 595, 842, 595, 842), related_object_type="page", summary="Inserted page 2"),
            _diff_item("D-002", None, 3, "page_inserted", "major", "", "新增投保告知附页 2", None, _bbox_dict(0, 0, 595, 842, 595, 842), related_object_type="page", summary="Inserted page 3"),
            _diff_item(
                "D-003", 6, 8, "amount", "critical",
                "80,000.00元", "40,000.00元",
                _find_text_bbox(a_dev3_old, 6, "80,000.00"),
                _find_text_bbox(a_dev3_new, 8, "40,000.00"),
                summary="Cancer hospitalization allowance changed on shifted page old P6 -> new P8.",
            ),
        ],
    )

    a_dev4_old = _tpl_dev_life_a4(shift_paragraphs=0.0, alt_seal=False)
    a_dev4_new = _tpl_dev_life_a4(shift_paragraphs=14.0, alt_seal=True)
    save_synthetic_pair(
        pair_id="ADV-DEV-004",
        tier="adversarial",
        split="dev",
        template_family_id="TPL-DEV-LIFE-A4",
        source_lineage_id="LIN-ADV-DEV-004",
        scenario_tags=["adv_bbox_mask_adjacent_diff"],
        old_bytes=a_dev4_old,
        new_bytes=a_dev4_new,
        process_desc="All 5 paragraphs on Page 3 shift down by +14pt (forming a union bounding box spanning y=110..425), while the red seal image inside that vertical span is altered.",
        expected_verdict="HAS_DIFFERENCES",
        comparison_scope="content_and_visual",
        page_mapping=_page_map_1to1(3),
        differences=[
            _diff_item(
                "D-001", 3, 3, "layout_shift", "minor",
                "5 paragraphs y=110..410", "5 paragraphs shifted +14pt",
                _bbox_dict(60, 98, 420, 420, 595, 842),
                _bbox_dict(60, 112, 420, 434, 595, 842),
                is_material=False,
                summary="Uniform +14pt paragraph shift on Page 3.",
            ),
            _diff_item(
                "D-002", 3, 3, "seal_stamp", "critical",
                "seal_110101_star", "seal_110999_square",
                _bbox_dict(420, 200, 495, 275, 595, 842),
                _bbox_dict(420, 200, 495, 275, 595, 842),
                related_object_type="seal_stamp",
                summary="Red seal inside shifted paragraph vertical span modified.",
            ),
        ],
    )

    # --- Adversarial / val (4) ---
    a_val1_base = _tpl_val_annuity_b5l()
    a_val1_old = _rasterize_doc_to_image_pdf(a_val1_base, dpi=160, shift_pt=(0.0, 0.0))
    a_val1_new = _rasterize_doc_to_image_pdf(a_val1_base, dpi=160, shift_pt=(24.0, 36.0))
    save_synthetic_pair(
        pair_id="ADV-VAL-001",
        tier="adversarial",
        split="val",
        template_family_id="TPL-VAL-ANNUITY-B5L",
        source_lineage_id="LIN-ADV-VAL-001",
        scenario_tags=["adv_global_page_shift"],
        old_bytes=a_val1_old,
        new_bytes=a_val1_new,
        process_desc="Full rasterized B5-landscape policy pages translated globally by (dx=+24pt, dy=+36pt) with unchanged content.",
        expected_verdict="NEEDS_REVIEW",
        comparison_scope="content_and_visual",
        page_mapping=_page_map_1to1(3),
        differences=[
            _diff_item(
                f"D-{i:03d}", i, i, "layout_shift", "minor",
                "origin=(0,0)", "shifted=(+24pt,+36pt)",
                _bbox_dict(0, 0, 708.7, 498.9, 708.7, 498.9),
                _bbox_dict(24, 36, 708.7, 498.9, 708.7, 498.9),
                is_material=False, related_object_type="page",
                summary=f"Page {i} whole-page translation (+24pt, +36pt) must remain traceable.",
            )
            for i in (1, 2, 3)
        ],
    )

    a_val2_old = _tpl_val_annuity_b5l(annuity_amt="20,000.00")
    a_val2_new_clean = _tpl_val_annuity_b5l(annuity_amt="30,000.00")
    a_val2_new = _rasterize_doc_to_image_pdf(
        a_val2_new_clean,
        dpi=180,
        garbled_text_overlay="\ufffd\ue001\ue002\ue003\ufffd\ue004\ue005\ue006\ufffd\ue007" * 4,
    )
    save_synthetic_pair(
        pair_id="ADV-VAL-002",
        tier="adversarial",
        split="val",
        template_family_id="TPL-VAL-ANNUITY-B5L",
        source_lineage_id="LIN-ADV-VAL-002",
        scenario_tags=["adv_tounicode_corruption"],
        old_bytes=a_val2_old,
        new_bytes=a_val2_new,
        process_desc="Old PDF is native clean text (20,000.00); New PDF is rasterized scan (30,000.00) overlaid with corrupted ToUnicode/PUA native text.",
        expected_verdict="HAS_DIFFERENCES",
        comparison_scope="content_and_visual",
        page_mapping=_page_map_1to1(3),
        differences=[
            _diff_item(
                "D-001", 1, 1, "amount", "critical",
                "20,000.00元", "30,000.00元",
                _find_text_bbox(a_val2_old, 1, "20,000.00"),
                _find_text_bbox(a_val2_new_clean, 1, "30,000.00"),
                summary="Annuity amount changed 20,000.00 -> 30,000.00 hidden behind corrupted ToUnicode text layer.",
            ),
            _diff_item(
                "D-002", 2, 2, "table_cell", "critical",
                "20,000.00", "30,000.00",
                _find_text_bbox(a_val2_old, 2, "20,000.00"),
                _find_text_bbox(a_val2_new_clean, 2, "30,000.00"),
                related_object_type="table_cell",
                summary="Table payout changed 20,000.00 -> 30,000.00 on Page 2.",
            ),
            _diff_item(
                "D-003", 1, 1, "font_encoding_cmap", "major",
                "clean_utf8_text", "garbled_pua_tounicode",
                None, _bbox_dict(40, 30, 300, 48, 708.7, 498.9),
                is_visible=False, related_object_type="font_cmap",
                summary="New PDF native text layer exhibits ToUnicode PUA/replacement corruption.",
            ),
        ],
    )

    a_val3_old_vec = _tpl_val_group_a4(benefit_limit="10,000.00")
    a_val3_new_vec = _tpl_val_group_a4(benefit_limit="70,000.00")
    a_val3_old = _rasterize_doc_to_image_pdf(a_val3_old_vec, dpi=150, shift_pt=(0.0, 0.0))
    # Shift by 4pt (~5px at 96DPI) so ECC aligns cleanly (dx > 1.5px) while local 1->7 digit delta gets diluted in global SSIM
    a_val3_new = _rasterize_doc_to_image_pdf(a_val3_new_vec, dpi=150, shift_pt=(4.0, 3.0))
    save_synthetic_pair(
        pair_id="ADV-VAL-003",
        tier="adversarial",
        split="val",
        template_family_id="TPL-VAL-GROUP-A4",
        source_lineage_id="LIN-ADV-VAL-003",
        scenario_tags=["adv_registration_erases_diff"],
        old_bytes=a_val3_old,
        new_bytes=a_val3_new,
        process_desc="Rasterized scan with small (4pt, 3pt) shift plus single-digit change (10,000.00 -> 70,000.00) inside Page 1 table.",
        expected_verdict="HAS_DIFFERENCES",
        comparison_scope="content_and_visual",
        page_mapping=_page_map_1to1(4),
        differences=[
            _diff_item(
                "D-001", 1, 1, "amount", "critical",
                "10,000.00", "70,000.00",
                _find_text_bbox(a_val3_old_vec, 1, "10,000.00"),
                _find_text_bbox(a_val3_new_vec, 1, "70,000.00"),
                summary="Single-digit table limit change (10,000.00 -> 70,000.00) combined with 4pt scan shift.",
            )
        ],
    )

    a_val4_old = _tpl_val_endorse_a4(mutate_widget_value_only=None)
    a_val4_new = _tpl_val_endorse_a4(mutate_widget_value_only="50%")
    save_synthetic_pair(
        pair_id="ADV-VAL-004",
        tier="adversarial",
        split="val",
        template_family_id="TPL-VAL-ENDORSE-A4",
        source_lineage_id="LIN-ADV-VAL-004",
        scenario_tags=["adv_visual_same_form_changed"],
        old_bytes=a_val4_old,
        new_bytes=a_val4_new,
        process_desc="Mutated AcroForm widget /V from (100%) to (50%) without regenerating /AP stream; rendered page pixels are 100% identical.",
        expected_verdict="HAS_DIFFERENCES",
        comparison_scope="pdf_object_and_integrity",
        page_mapping=_page_map_1to1(1),
        differences=[
            _diff_item(
                "D-001", 1, 1, "acroform_field", "critical",
                "BeneficiaryShare=100%", "BeneficiaryShare=50%",
                _bbox_dict(175, 180, 265, 204, 595, 842),
                _bbox_dict(175, 180, 265, 204, 595, 842),
                is_visible=False, related_object_type="acroform_field",
                summary="AcroForm BeneficiaryShare value altered 100% -> 50% with unchanged visual appearance.",
            )
        ],
    )

    # --- Adversarial / blind_test (5) ---
    a_bld1_old = _tpl_blind_ci_letter(hybrid_small_image_amount="100,000")
    a_bld1_new = _tpl_blind_ci_letter(hybrid_small_image_amount="700,000")
    save_synthetic_pair(
        pair_id="ADV-BLIND-001",
        tier="adversarial",
        split="blind_test",
        template_family_id="TPL-BLIND-CI-LETTER",
        source_lineage_id="LIN-ADV-BLIND-001",
        scenario_tags=["adv_tiny_digit_in_image"],
        old_bytes=a_bld1_old,
        new_bytes=a_bld1_new,
        process_desc="Hybrid page with >220 native chars plus a ~5% page-area embedded endorsement image where 100,000 -> 700,000.",
        expected_verdict="HAS_DIFFERENCES",
        comparison_scope="content_and_visual",
        page_mapping=_page_map_1to1(3),
        differences=[
            _diff_item(
                "D-001", 1, 1, "amount", "critical",
                "加保金额：100,000", "加保金额：700,000",
                _bbox_dict(56, 420, 256, 540, 612, 792),
                _bbox_dict(56, 420, 256, 540, 612, 792),
                related_object_type="image_xobject",
                summary="Single-digit change (100,000 -> 700,000) inside small embedded endorsement image on dense native text page.",
            )
        ],
    )

    a_bld2_old = _tpl_blind_pension_a4(
        p1_rows=[["1", "10,000.00"], ["2", "20,000.00"]],
        p2_rows=[["3", "30,000.00"], ["4", "40,000.00"]],
        reorder_annex_pages=False,
    )
    a_bld2_new = _tpl_blind_pension_a4(
        p1_rows=[["1", "10,000.00"], ["2", "20,000.00"]],
        p2_rows=[["3", "30,000.00"], ["4", "40,000.00"]],
        reorder_annex_pages=True,
    )
    save_synthetic_pair(
        pair_id="ADV-BLIND-002",
        tier="adversarial",
        split="blind_test",
        template_family_id="TPL-BLIND-PENSION-A4",
        source_lineage_id="LIN-ADV-BLIND-002",
        scenario_tags=["adv_similar_template_pages"],
        old_bytes=a_bld2_old,
        new_bytes=a_bld2_new,
        process_desc="Swapped two >94%-identical annex template pages (附表一 / ANNEX-01 vs 附表二 / ANNEX-02).",
        expected_verdict="HAS_DIFFERENCES",
        comparison_scope="content_and_visual",
        page_mapping=[
            {"relation_id": "PM-001", "relation_type": "one_to_one", "old_pages": [1], "new_pages": [1], "old_page": 1, "new_page": 1, "annotation_status": "confirmed", "notes": "P1 unchanged"},
            {"relation_id": "PM-002", "relation_type": "one_to_one", "old_pages": [2], "new_pages": [2], "old_page": 2, "new_page": 2, "annotation_status": "confirmed", "notes": "P2 unchanged"},
            {"relation_id": "PM-003", "relation_type": "reordered_1_to_1", "old_pages": [3], "new_pages": [4], "old_page": 3, "new_page": 4, "annotation_status": "confirmed", "notes": "Annex 1 moved from P3 to P4"},
            {"relation_id": "PM-004", "relation_type": "reordered_1_to_1", "old_pages": [4], "new_pages": [3], "old_page": 4, "new_page": 3, "annotation_status": "confirmed", "notes": "Annex 2 moved from P4 to P3"},
        ],
        differences=[
            _diff_item(
                "D-001", 3, 4, "page_reordered", "major",
                "P3=附表一, P4=附表二", "P3=附表二, P4=附表一",
                _bbox_dict(0, 0, 595, 842, 595, 842),
                _bbox_dict(0, 0, 595, 842, 595, 842),
                related_object_type="page",
                summary="Two highly similar annex template pages swapped order (3<->4).",
            )
        ],
    )

    a_bld3_old = _tpl_blind_pension_a4(
        p1_rows=[["1", "10,000.00"], ["2", "20,000.00"]],
        p2_rows=[["3", "30,000.00"], ["4", "40,000.00"]],
        draw_red_slash_in_table=False,
    )
    a_bld3_new = _tpl_blind_pension_a4(
        p1_rows=[["1", "10,000.00"], ["2", "20,000.00"]],
        p2_rows=[["3", "30,000.00"], ["4", "40,000.00"]],
        draw_red_slash_in_table=True,
    )
    save_synthetic_pair(
        pair_id="ADV-BLIND-003",
        tier="adversarial",
        split="blind_test",
        template_family_id="TPL-BLIND-PENSION-A4",
        source_lineage_id="LIN-ADV-BLIND-003",
        scenario_tags=["adv_fusion_suppresses_diff"],
        old_bytes=a_bld3_old,
        new_bytes=a_bld3_new,
        process_desc="Identical table cells on Page 2, but new.pdf draws a 3pt red vector cancellation slash across the interior of the bordered table.",
        expected_verdict="HAS_DIFFERENCES",
        comparison_scope="content_and_visual",
        page_mapping=_page_map_1to1(4),
        differences=[
            _diff_item(
                "D-001", None, 2, "vector_graphic", "critical",
                "", "red_vector_cancellation_slash",
                None, _bbox_dict(73, 123, 407, 177, 595, 842),
                related_object_type="vector_path",
                summary="Red vector cancellation line added inside matched table bbox on Page 2.",
            )
        ],
    )

    a_bld4_old = _tpl_blind_sig_a4(draft_layer_on=False, with_signature=False, renumber_recompress=False)
    a_bld4_new = _tpl_blind_sig_a4(draft_layer_on=False, with_signature=False, renumber_recompress=True)
    save_synthetic_pair(
        pair_id="ADV-BLIND-004",
        tier="adversarial",
        split="blind_test",
        template_family_id="TPL-BLIND-SIG-A4",
        source_lineage_id="LIN-ADV-BLIND-004",
        scenario_tags=["adv_object_renumber_no_diff"],
        old_bytes=a_bld4_old,
        new_bytes=a_bld4_new,
        process_desc="Identical visual and semantic content; new.pdf adds unreferenced null xrefs, shifts object numbers, and uses deflate=False vs True.",
        expected_verdict="CONSISTENT",
        comparison_scope="both",
        page_mapping=_page_map_1to1(1),
        differences=[],
    )

    a_bld5_old = _tpl_blind_sig_a4(draft_layer_on=False, with_signature=True, tamper_signed_bytes=False)
    a_bld5_new = _tpl_blind_sig_a4(draft_layer_on=False, with_signature=True, tamper_signed_bytes=True)
    save_synthetic_pair(
        pair_id="ADV-BLIND-005",
        tier="adversarial",
        split="blind_test",
        template_family_id="TPL-BLIND-SIG-A4",
        source_lineage_id="LIN-ADV-BLIND-005",
        scenario_tags=["adv_visual_same_sig_invalidated"],
        old_bytes=a_bld5_old,
        new_bytes=a_bld5_new,
        process_desc="100% pixel-identical visible page and seal appearance; old.pdf has valid PKCS#7 RSA-2048 signature while new.pdf modifies 1 byte inside signed ByteRange.",
        expected_verdict="HAS_DIFFERENCES",
        comparison_scope="pdf_object_and_integrity",
        page_mapping=_page_map_1to1(1),
        differences=[
            _diff_item(
                "D-001", 1, 1, "digital_signature", "critical",
                "InsurerDigitalSeal:pkcs7_digest_valid", "InsurerDigitalSeal:pkcs7_digest_invalid_tampered",
                _bbox_dict(390, 660, 510, 760, 595, 842),
                _bbox_dict(390, 660, 510, 760, 595, 842),
                is_visible=False, related_object_type="digital_signature",
                summary="Digital signature cryptographic verification fails in new PDF despite identical visual seal.",
            )
        ],
    )

    # ==================== C. REAL-WORLD DATASET (6 PAIRS, EXTERNAL GITIGNORED, ZERO PII) ====================

    def add_real_self_pair(pair_id: str, split: str, tpl_id: str, lin_id: str, rel_path: str, tag: str) -> None:
        full_path = repo_root / rel_path
        sha = sha256_file(full_path)
        doc = pymupdf.open(str(full_path))
        pcount = int(doc.page_count)
        doc.close()
        records.append(
            _build_record(
                pair_id=pair_id,
                tier="real_world",
                split=split,
                template_family_id=tpl_id,
                source_lineage_id=lin_id,
                scenario_tags=[tag, "real_self_zero_diff", "real_gm_signature"],
                old_rel_path=rel_path,
                new_rel_path=rel_path,
                old_sha=sha,
                new_sha=sha,
                old_pages=pcount,
                new_pages=pcount,
                external_gitignored=True,
                source_type="real_business_policy_gitignored",
                desensitization_status="raw_restricted_local_only_no_pii_in_gt",
                process_desc=f"In-place self-comparison of real business PDF ({pcount} pages); referenced externally without copying.",
                expected_verdict="CONSISTENT",
                comparison_scope="content_and_visual",
                page_mapping=_page_map_1to1(pcount, note="Identical real contract self-pair"),
                differences=[],
                qc=_qc_block(),
            )
        )

    add_real_self_pair(
        "REAL-DEV-SELF-202611180000798881",
        "dev",
        "TPL-REAL-68P-A",
        "LIN-REAL-68P-A",
        "newContracts/202611180000798881.pdf",
        "real_ess_pdf_68p",
    )
    add_real_self_pair(
        "REAL-DEV-SELF-8808128326426688",
        "dev",
        "TPL-REAL-68P-B",
        "LIN-REAL-68P-B",
        "newContracts/8808128326426688.pdf",
        "real_itext_ess_68p",
    )
    add_real_self_pair(
        "REAL-VAL-SELF-2026509234238988",
        "val",
        "TPL-REAL-MANTANGHONG-54P",
        "LIN-REAL-MANTANGHONG-OLD",
        "oldContracts/2026509234238988.pdf",
        "real_old_mantanghong_54p",
    )

    # Real paired cross-generator contract: 2026509234238988 (54p old vs 56p new)
    r_val_old_p = repo_root / "oldContracts/2026509234238988.pdf"
    r_val_new_p = repo_root / "newContracts/2026509234238988.pdf"
    r_val_old_sha = sha256_file(r_val_old_p)
    r_val_new_sha = sha256_file(r_val_new_p)
    r_val_pm: list[dict[str, Any]] = []
    confirmed_anchors = {
        1: (1, "Cover image page"),
        2: (2, "Inside cover / back-of-cover page"),
        3: (3, "Policy title & number page"),
        4: (4, "Policy index/header page"),
        5: (5, "Policy schedule page"),
        6: (6, "Special endorsement page"),
        9: (9, "Application form page 1"),
        48: (50, "Customer service guide 06/09"),
        49: (51, "Customer service guide 07/09"),
        50: (52, "Customer service guide 08/09"),
        53: (55, "Back cover blank/graphic page"),
        54: (56, "Back cover image page"),
    }
    used_new_rval: set[int] = set()
    for op in range(1, 55):
        if op in confirmed_anchors:
            np_no, note = confirmed_anchors[op]
            used_new_rval.add(np_no)
            r_val_pm.append({
                "relation_id": f"PM-O{op:02d}",
                "relation_type": "one_to_one",
                "old_pages": [op],
                "new_pages": [np_no],
                "old_page": op,
                "new_page": np_no,
                "annotation_status": "confirmed",
                "notes": note,
            })
        else:
            r_val_pm.append({
                "relation_id": f"PM-O{op:02d}",
                "relation_type": "uncertain",
                "old_pages": [op],
                "new_pages": [],
                "old_page": op,
                "new_page": None,
                "annotation_status": "pending_dual_human_review",
                "notes": "Cross-generator old(54p) vs new(56p) interior clause/scan page; awaiting dual human arbitration without PII export.",
            })
    for np_no in range(1, 57):
        if np_no not in used_new_rval:
            r_val_pm.append({
                "relation_id": f"PM-N{np_no:02d}",
                "relation_type": "uncertain",
                "old_pages": [],
                "new_pages": [np_no],
                "old_page": None,
                "new_page": np_no,
                "annotation_status": "pending_dual_human_review",
                "notes": "New PDF page in 54p vs 56p pair awaiting full interior alignment arbitration.",
            })

    records.append(
        _build_record(
            pair_id="REAL-VAL-PAIR-2026509234238988",
            tier="real_world",
            split="val",
            template_family_id="TPL-REAL-MANTANGHONG-54P",
            source_lineage_id="LIN-REAL-MANTANGHONG-PAIR",
            scenario_tags=["real_cross_generator_pair", "real_page_count_diff", "real_tounicode_uffff", "real_gm_signature"],
            old_rel_path="oldContracts/2026509234238988.pdf",
            new_rel_path="newContracts/2026509234238988.pdf",
            old_sha=r_val_old_sha,
            new_sha=r_val_new_sha,
            old_pages=54,
            new_pages=56,
            external_gitignored=True,
            source_type="real_business_policy_gitignored",
            desensitization_status="raw_restricted_local_only_no_pii_in_gt",
            process_desc="Real paired old (ESS-PDF 1.5.1, 54p) vs new (iText 2.1.5 + ESS-PDF 1.5.1, 56p) contract; structural & non-PII facts verified in-place.",
            expected_verdict="HAS_DIFFERENCES",
            comparison_scope="both",
            page_mapping=r_val_pm,
            differences=[
                _diff_item(
                    "D-001", None, None, "page_inserted", "major",
                    "54 pages", "56 pages (+2 pages)",
                    None, None, related_object_type="page",
                    summary="Total page count increased from 54 (old) to 56 (new).",
                ),
                _diff_item(
                    "D-002", 1, 1, "page_geometry", "minor",
                    "708.7x498.9", "728.5x515.9 (and 754.0x532.9 on P2)",
                    _bbox_dict(0, 0, 708.7, 498.9, 708.7, 498.9),
                    _bbox_dict(0, 0, 728.5, 515.9, 728.5, 515.9),
                    is_material=False, related_object_type="page_box",
                    summary="Cross-generator page dimensions differ on cover and several interior pages.",
                ),
                _diff_item(
                    "D-003", None, 26, "font_encoding_cmap", "major",
                    "standard_cid_text", "replacement_uffff_chars (read_ratio=0.171)",
                    None, _bbox_dict(0, 0, 728.5, 515.9, 728.5, 515.9),
                    is_visible=False, related_object_type="font_cmap",
                    summary="New PDF exhibits U+FFFF/CMap corruption on scanned/re-OCR pages (e.g. P26, P45, P48..54).",
                ),
                _diff_item(
                    "D-004", None, 53, "text_replace", "major",
                    "瑞众人寿保险有限责任公司 (service guide)", "瑞众人寿保险有限灵任公司 / 夷任公司 (OCR-baked typo on new P53-P54)",
                    None, _bbox_dict(0, 0, 708.7, 499.0, 708.7, 499.0),
                    related_object_type="text_run",
                    summary="Confirmed non-PII company-name character corruption in new P53/P54 OCR layer.",
                ),
                _diff_item(
                    "D-005", None, None, "digital_signature", "info",
                    "BJCA.pkcs7.detached (3 EOFs)", "BJCA.pkcs7.detached (3 EOFs, distinct signature objects)",
                    None, None,
                    is_material=False, is_visible=False, related_object_type="digital_signature",
                    status="pending_dual_human_review",
                    summary="GM SM2 BJCA detached signature differs between old and new revisions; cryptographic trust requires GM verification.",
                ),
            ],
            qc=_qc_block(
                mode="structural_verified_plus_pending_dual_human_review",
                uncertainties=[
                    "Interior pages 7-8 and 10-47 involve scanned vs native cross-generator differences and customer data; full page-by-page business-value equivalence awaits offline dual human review."
                ],
            ),
        )
    )

    add_real_self_pair(
        "REAL-BLIND-SELF-8808128326495588",
        "blind_test",
        "TPL-REAL-CHANGQINGSHU-122P",
        "LIN-REAL-CHANGQINGSHU-OLD",
        "oldContracts/8808128326495588.pdf",
        "real_old_changqingshu_122p",
    )

    # Real paired cross-generator contract: 8808128326495588 (122p old vs 122p new)
    r_bld_old_p = repo_root / "oldContracts/8808128326495588.pdf"
    r_bld_new_p = repo_root / "newContracts/8808128326495588.pdf"
    r_bld_old_sha = sha256_file(r_bld_old_p)
    r_bld_new_sha = sha256_file(r_bld_new_p)
    r_bld_pm: list[dict[str, Any]] = []
    for pno in range(1, 123):
        is_anchor = pno in {1, 2, 121, 122}
        r_bld_pm.append({
            "relation_id": f"PM-{pno:03d}",
            "relation_type": "one_to_one" if is_anchor else "uncertain",
            "old_pages": [pno],
            "new_pages": [pno] if is_anchor else [],
            "old_page": pno,
            "new_page": pno if is_anchor else None,
            "annotation_status": "confirmed" if is_anchor else "pending_dual_human_review",
            "notes": "Confirmed cover/back page" if is_anchor else "122-page cross-generator interior page awaiting dual human review",
        })
    for pno in range(1, 123):
        if pno not in {1, 2, 121, 122}:
            r_bld_pm.append({
                "relation_id": f"PM-N{pno:03d}",
                "relation_type": "uncertain",
                "old_pages": [],
                "new_pages": [pno],
                "old_page": None,
                "new_page": pno,
                "annotation_status": "pending_dual_human_review",
                "notes": "122-page cross-generator new PDF interior page awaiting dual human review",
            })

    records.append(
        _build_record(
            pair_id="REAL-BLIND-PAIR-8808128326495588",
            tier="real_world",
            split="blind_test",
            template_family_id="TPL-REAL-CHANGQINGSHU-122P",
            source_lineage_id="LIN-REAL-CHANGQINGSHU-PAIR",
            scenario_tags=["real_cross_generator_pair", "real_122p_scale", "real_rotation_270_to_0", "real_tounicode_uffff", "real_gm_signature"],
            old_rel_path="oldContracts/8808128326495588.pdf",
            new_rel_path="newContracts/8808128326495588.pdf",
            old_sha=r_bld_old_sha,
            new_sha=r_bld_new_sha,
            old_pages=122,
            new_pages=122,
            external_gitignored=True,
            source_type="real_business_policy_gitignored",
            desensitization_status="raw_restricted_local_only_no_pii_in_gt",
            process_desc="Real paired 122-page old (ESS-PDF 1.5.1) vs new (iText 2.1.5 + ESS-PDF 1.5.1) contract; structural differences verified in-place.",
            expected_verdict="UNCERTAIN",
            comparison_scope="both",
            page_mapping=r_bld_pm,
            differences=[
                _diff_item(
                    "D-001", 111, 111, "page_geometry", "major",
                    "rotation=270 on P111..P120", "rotation=0 on P111..P120",
                    _bbox_dict(0, 0, 708.8, 498.9, 708.8, 498.9),
                    _bbox_dict(0, 0, 708.7, 498.9, 708.7, 498.9),
                    is_material=False, related_object_type="page_box",
                    summary="Pages 111-120 carry rotation=270 in old PDF vs rotation=0 in new PDF.",
                ),
                _diff_item(
                    "D-002", None, 30, "font_encoding_cmap", "major",
                    "readable_native_text", "replacement_uffff_chars (new P12, P30, P31, P111..118)",
                    None, _bbox_dict(0, 0, 728.5, 515.9, 728.5, 515.9),
                    is_visible=False, related_object_type="font_cmap",
                    summary="New PDF exhibits U+FFFF/CMap corruption on pages 12, 30, 31, and 111-118.",
                ),
                _diff_item(
                    "D-003", None, None, "digital_signature", "info",
                    "BJCA.pkcs7.detached (3 EOFs)", "BJCA.pkcs7.detached (3 EOFs, distinct signature objects)",
                    None, None,
                    is_material=False, is_visible=False, related_object_type="digital_signature",
                    status="pending_dual_human_review",
                    summary="GM SM2 BJCA detached signature differs between old and new revisions.",
                ),
            ],
            qc=_qc_block(
                mode="structural_verified_plus_pending_dual_human_review",
                uncertainties=[
                    "Whether substantive business-value differences exist in interior pages 3-120 (beyond cross-generator rotation, CMap corruption, and rasterization) awaits offline dual human arbitration."
                ],
            ),
        )
    )

    # Write per-pair annotation files & build manifest.json
    manifest_pairs: list[dict[str, Any]] = []
    splits_summary: dict[str, dict[str, Any]] = {
        s: {"count": 0, "tiers": {"controlled": 0, "real_world": 0, "adversarial": 0}, "template_families": []}
        for s in ("dev", "val", "blind_test")
    }

    for rec in records:
        validate_annotation_record(rec)
        tier_dir = ann_root / rec["dataset_tier"]
        tier_dir.mkdir(parents=True, exist_ok=True)
        ann_file = tier_dir / f"{rec['document_pair_id']}.json"
        ann_file.write_text(json.dumps(rec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        manifest_pairs.append(
            {
                "document_pair_id": rec["document_pair_id"],
                "dataset_tier": rec["dataset_tier"],
                "split": rec["split"],
                "template_family_id": rec["template_family_id"],
                "source_lineage_id": rec["source_lineage_id"],
                "scenario_tags": rec["scenario_tags"],
                "expected_verdict": rec["expected_verdict"],
                "comparison_scope": rec["comparison_scope"],
                "annotation_path": ann_file.relative_to(repo_root).as_posix(),
                "old_pdf_path": rec["old_pdf"]["path"],
                "new_pdf_path": rec["new_pdf"]["path"],
                "old_pdf_hash": rec["old_pdf_hash"],
                "new_pdf_hash": rec["new_pdf_hash"],
                "external_gitignored": rec["old_pdf"]["external_gitignored"],
            }
        )
        sp = splits_summary[rec["split"]]
        sp["count"] += 1
        sp["tiers"][rec["dataset_tier"]] += 1
        if rec["template_family_id"] not in sp["template_families"]:
            sp["template_families"].append(rec["template_family_id"])

    manifest = {
        "manifest_version": SCHEMA_VERSION,
        "dataset_version": DATASET_VERSION,
        "created_at": REVIEW_TS,
        "total_pairs": len(manifest_pairs),
        "splits_summary": splits_summary,
        "pairs": manifest_pairs,
    }
    (gt_root / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    validate_manifest_and_corpus(repo_root)
    return manifest


if __name__ == "__main__":
    out = build_all()
    print(f"Built Ground Truth corpus {out['dataset_version']}: total_pairs={out['total_pairs']}")
    for split_name, info in out["splits_summary"].items():
        print(f"  {split_name}: {info}")
