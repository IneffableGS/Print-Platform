"""Round 2 下游证据/对象/裁定专项单元测试：P0-3 不可变证据与安全融合 + P0-5 PDF 对象与国密/CMS 签章 + P0-4 独立三维评分与 Fail-Closed。"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import io
from pathlib import Path
import re

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import pkcs7
from cryptography.x509.oid import NameOID
import numpy as np
from PIL import Image
import pymupdf
import pytest

from app.services.batch_audit import _SECTION_MAP
from app.services.pdf_compare.engine import compare_pdf_bytes
from app.services.pdf_compare.evidence import DifferenceEvidence, EvidenceLedger, EvidenceRelation
from app.services.pdf_compare.fusion import collect_explained_boxes, dedupe_and_cluster_structural_diffs
from app.services.pdf_compare.objects import inspect_pdf_objects
from app.services.records import _compare_diffs


def _simple_pdf(text: str = "Hello Policy") -> bytes:
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    if text:
        page.insert_text(pymupdf.Point(72, 100), text, fontname="helv", fontsize=11)
    raw = doc.tobytes()
    doc.close()
    return raw


def _sign_pdf_cms_rsa(pdf_bytes: bytes) -> bytes:
    """用 cryptography 生成真实可密码学验签的标准 RSA-SHA256 PKCS#7 detached PDF 签章字节流。"""
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    now = datetime.now(timezone.utc)
    subject = issuer = x509.Name(
        [
            x509.NameAttribute(NameOID.COUNTRY_NAME, "CN"),
            x509.NameAttribute(NameOID.COMMON_NAME, "UnitTest RSA Signer"),
        ]
    )
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=30))
        .sign(key, hashes.SHA256())
    )

    # 构造干净的两段字节区：prefix + /ByteRange [0 len1 off2 len2] /Contents <HEX_PAD> + suffix
    placeholder_hex = "0" * 8192
    br_placeholder = "/ByteRange [ 0000000000 0000000000 0000000000 0000000000 ]"
    sig_dict_tmpl = (
        f"\n100 0 obj\n<< /Type /Sig /Filter /Adobe.PPKLite /SubFilter /adbe.pkcs7.detached "
        f"{br_placeholder} /Contents <{placeholder_hex}> /Reason (TestSign) >>\nendobj\n"
    ).encode("ascii")

    base = pdf_bytes.rstrip(b"\r\n")
    sig_start = len(base)
    full = bytearray(base + sig_dict_tmpl)

    hex_open = full.index(b"<" + placeholder_hex.encode("ascii"))
    hex_close = hex_open + 1 + len(placeholder_hex) + 1
    off1 = 0
    len1 = hex_open
    off2 = hex_close
    len2 = len(full) - off2

    br_real = f"/ByteRange [ {off1} {len1} {off2} {len2} ]".encode("ascii")
    assert len(br_real) <= len(br_placeholder.encode("ascii"))
    br_pos = full.index(br_placeholder.encode("ascii"))
    full[br_pos : br_pos + len(br_placeholder)] = br_real.ljust(len(br_placeholder), b" ")

    to_sign = bytes(full[:len1] + full[off2:])
    der_sig = (
        pkcs7.PKCS7SignatureBuilder()
        .set_data(to_sign)
        .add_signer(cert, key, hashes.SHA256())
        .sign(
            serialization.Encoding.DER,
            [pkcs7.PKCS7Options.DetachedSignature, pkcs7.PKCS7Options.Binary],
        )
    )
    hex_sig = der_sig.hex().encode("ascii")
    assert len(hex_sig) <= len(placeholder_hex)
    full[hex_open + 1 : hex_open + 1 + len(hex_sig)] = hex_sig
    return bytes(full)


# ---------------------------------------------------------------------------
# 一、P0-3：不可变证据账本、严禁表格乱序洗白、像素屏蔽保护与矢量防漏检
# ---------------------------------------------------------------------------
def test_p03_immutable_ledger_and_no_table_row_swap_whitewash() -> None:
    # 1) 验证 DifferenceEvidence 不可变性与像素清洗
    ledger = EvidenceLedger()
    raw_diffs = [
        {
            "diffType": "numeric",
            "risk": "high",
            "confidence": 0.9,
            "needsReview": True,
            "oldPage": 1,
            "newPage": 1,
            "oldText": "12,000.00",
            "newText": "25,000.00",
            "oldBBoxPdf": {"x0": 100, "y0": 200, "x1": 180, "y1": 220},
            "newBBoxPdf": {"x0": 100, "y0": 200, "x1": 180, "y1": 220},
            "method": "pymupdf-text-block",
            "evidence": {"kind": "replace", "thumb": np.zeros((32, 32, 3), dtype=np.uint8)},
        }
    ]
    eids = ledger.record(raw_diffs)
    assert eids == ["EV-0001"]
    exported = ledger.export_raw_evidences()
    assert len(exported) == 1
    assert exported[0]["evidenceId"] == "EV-0001"
    assert "thumb" not in exported[0]["payload"]
    with pytest.raises(Exception):
        ledger._evidences[0].risk = "low"  # type: ignore[misc]

    # 2) 验证表格两行金额互换（字面子串全集相同，但行内配对错位）严禁被洗白为 table_structure_degraded！
    old_pages = [
        {
            "pageNumber": 1,
            "width": 595.0,
            "height": 842.0,
            "normText": "保单年度现金价值112000.00225000.00",
            "tables": [
                {
                    "bbox": [50.0, 100.0, 450.0, 260.0],
                    "header": ["保单年度", "现金价值"],
                    "rows": [["1", "12,000.00"], ["2", "25,000.00"]],
                }
            ],
        }
    ]
    new_pages = [
        {
            "pageNumber": 1,
            "width": 595.0,
            "height": 842.0,
            "normText": "保单年度现金价值125000.00212000.00",
            "lineText": "保单年度 现金价值\n1 25,000.00\n2 12,000.00",
            "blocks": [
                {"text": "保单年度 现金价值", "bbox": [55.0, 105.0, 400.0, 125.0], "spans": []},
                {"text": "1 25,000.00", "bbox": [55.0, 145.0, 400.0, 165.0], "spans": []},
                {"text": "2 12,000.00", "bbox": [55.0, 185.0, 400.0, 205.0], "spans": []},
            ],
            "tables": [],
        }
    ]
    swap_diffs = [
        {
            "diffType": "table_data",
            "risk": "high",
            "confidence": 0.9,
            "needsReview": True,
            "oldPage": 1,
            "newPage": 1,
            "oldText": "缺失表格",
            "newText": "",
            "oldBBoxPdf": {"x0": 50.0, "y0": 100.0, "x1": 450.0, "y1": 260.0},
            "newBBoxPdf": None,
            "method": "table-comparator",
            "evidence": {"kind": "missing_table"},
        },
        {
            "diffType": "numeric",
            "risk": "high",
            "confidence": 0.9,
            "needsReview": True,
            "oldPage": 1,
            "newPage": None,
            "oldText": "1 12,000.00",
            "newText": "",
            "oldBBoxPdf": {"x0": 55.0, "y0": 145.0, "x1": 400.0, "y1": 165.0},
            "newBBoxPdf": None,
            "method": "pymupdf-text-block",
            "evidence": {"kind": "delete", "oldNorm": "112000.00"},
        },
    ]
    l2 = EvidenceLedger()
    fused = dedupe_and_cluster_structural_diffs(swap_diffs, old_pages=old_pages, new_pages=new_pages, ledger=l2)
    assert any(d["diffType"] == "table_data" and d["risk"] == "high" for d in fused)
    assert not any((d.get("evidence") or {}).get("kind") == "table_structure_degraded" for d in fused)
    assert l2.export_unresolved_conflicts()


def test_p03_cluster_union_and_missing_table_never_mask_visual_diff_and_drawing_fixes() -> None:
    # 1) collect_explained_boxes 严禁把 global_margin_shift 并集大框与 missing_table 框加入屏蔽清单
    diffs = [
        {
            "diffType": "layout",
            "oldPage": 1,
            "newPage": 1,
            "oldBBoxPdf": {"x0": 40.0, "y0": 60.0, "x1": 550.0, "y1": 780.0},
            "newBBoxPdf": {"x0": 50.0, "y0": 70.0, "x1": 560.0, "y1": 790.0},
            "method": "pymupdf-text-block",
            "evidence": {
                "kind": "global_margin_shift",
                "memberBoxes": [
                    {
                        "oldBBoxPdf": {"x0": 50.0, "y0": 80.0, "x1": 150.0, "y1": 100.0},
                        "newBBoxPdf": {"x0": 60.0, "y0": 90.0, "x1": 160.0, "y1": 110.0},
                    }
                ],
            },
        },
        {
            "diffType": "table_data",
            "oldPage": 1,
            "newPage": 1,
            "oldBBoxPdf": {"x0": 60.0, "y0": 200.0, "x1": 500.0, "y1": 600.0},
            "newBBoxPdf": None,
            "method": "table-comparator",
            "evidence": {"kind": "missing_table"},
        },
    ]
    exp = collect_explained_boxes(diffs)
    old_boxes, new_boxes = exp[(1, 1)]
    assert old_boxes == [[50.0, 80.0, 150.0, 100.0]]
    assert new_boxes == [[60.0, 90.0, 160.0, 110.0]]

    # 2) 表内彩色矢量印章不得跳过；超过 40 个矢量必须输出显式截断汇总证据
    def _table_with_stamp(with_stamp: bool, extra_drawings: int = 0) -> bytes:
        doc = pymupdf.open()
        p = doc.new_page(width=595, height=842)
        # 手工网格线（触发 _from_blocks / table detect）
        for y in (120, 160, 220):
            p.draw_line(pymupdf.Point(60, y), pymupdf.Point(500, y), color=(0, 0, 0), width=0.8)
        for x in (60, 250, 500):
            p.draw_line(pymupdf.Point(x, 120), pymupdf.Point(x, 220), color=(0, 0, 0), width=0.8)
        p.insert_text(pymupdf.Point(75, 145), "Item", fontsize=11)
        p.insert_text(pymupdf.Point(265, 145), "Amount", fontsize=11)
        p.insert_text(pymupdf.Point(75, 195), "Sum Insured", fontsize=11)
        p.insert_text(pymupdf.Point(265, 195), "100,000.00", fontsize=11)
        if with_stamp:
            p.draw_circle(pymupdf.Point(420, 190), 22, color=(0.85, 0.1, 0.1), width=2.0)
        for k in range(extra_drawings):
            yy = 300 + (k % 25) * 14
            xx = 70 + (k // 25) * 120
            p.draw_circle(pymupdf.Point(xx, yy), 4, color=(0.1, 0.4, 0.8), width=1.2)
        raw = doc.tobytes()
        doc.close()
        return raw

    res_stamp = compare_pdf_bytes(
        _table_with_stamp(False),
        _table_with_stamp(True),
        task_id="R2-STAMP1",
        old_name="o.pdf",
        new_name="n.pdf",
    )
    assert any(
        d["method"] == "pymupdf-drawing" and (d.get("evidence") or {}).get("kind") == "added_drawing"
        for d in res_stamp["diffs"]
    )

    res_trunc = compare_pdf_bytes(
        _table_with_stamp(False, extra_drawings=0),
        _table_with_stamp(False, extra_drawings=48),
        task_id="R2-TRUNC1",
        old_name="o.pdf",
        new_name="n.pdf",
    )
    assert any(
        (d.get("evidence") or {}).get("kind") == "added_drawing_truncated"
        and (d.get("evidence") or {}).get("truncated") is True
        and int((d.get("evidence") or {}).get("totalCount") or 0) == 48
        for d in res_trunc["diffs"]
    )


# ---------------------------------------------------------------------------
# 二、P0-5：语义级 PDF 对象（AcroForm/Link/Attachment/Annot/OCG/Meta/Boxes）+ CMS & 国密签章
# ---------------------------------------------------------------------------
def test_p05_semantic_objects_and_cms_rsa_plus_real_gm_signatures() -> None:
    # 1) 构造全类别对象篡改：AcroForm /V + Link URI + Attachment SHA + Annotation + OCG + Metadata + TrimBox
    def _build_obj_pdf(tampered: bool) -> bytes:
        doc = pymupdf.open()
        page = doc.new_page(width=595, height=842)
        page.insert_text(pymupdf.Point(72, 100), "Policy Contract Object Inspection Page", fontsize=11)
        doc.set_metadata({"title": "Contract V2" if tampered else "Contract V1", "author": "QA"})

        w = pymupdf.Widget()
        w.field_type = pymupdf.PDF_WIDGET_TYPE_TEXT
        w.field_name = "BeneficiaryShare"
        w.field_value = "50%" if tampered else "100%"
        w.rect = pymupdf.Rect(170, 180, 260, 204)
        page.add_widget(w)

        page.insert_link(
            {"kind": pymupdf.LINK_URI, "from": pymupdf.Rect(100, 130, 300, 150), "uri": "https://evil.test/v1" if tampered else "https://safe.test/v1"}
        )
        doc.embfile_add("rate.csv", b"1,99999" if tampered else b"1,12000")
        ocg_xref = doc.add_ocg("WatermarkLayer", on=not tampered)
        page.draw_rect(pymupdf.Rect(400, 120, 460, 140), color=(0.2, 0.2, 0.2), oc=ocg_xref)
        if tampered:
            page.add_text_annot(pymupdf.Point(480, 220), "Approved Stamp Note")
            page.set_cropbox(pymupdf.Rect(10, 10, 585, 832))
        raw = doc.tobytes()
        doc.close()
        return raw

    res_obj = compare_pdf_bytes(_build_obj_pdf(False), _build_obj_pdf(True), task_id="R2-OBJ1", old_name="o.pdf", new_name="n.pdf")
    kinds = {(d.get("evidence") or {}).get("kind") for d in res_obj["diffs"]}
    assert {"acroform_field", "hyperlink", "attachment", "ocg_layer", "annotation", "metadata", "page_geometry"} <= kinds
    assert res_obj["verdictCode"] == "HAS_DIFFERENCES"
    assert res_obj["summary"]["coverage"]["objects"] == "verified"

    # 重压缩负样本（garbage=4, deflate=True 重序列化同一 PDF）：必须零误报 CONSISTENT
    base_bytes = _build_obj_pdf(False)
    d_recomp = pymupdf.open(stream=base_bytes, filetype="pdf")
    recompressed = d_recomp.tobytes(garbage=4, deflate=True)
    d_recomp.close()
    res_neg = compare_pdf_bytes(base_bytes, recompressed, task_id="R2-RECOMP", old_name="o.pdf", new_name="n.pdf")
    assert res_neg["verdict"] == "一致"
    assert res_neg["verdictCode"] == "CONSISTENT"

    # 2) 标准 CMS RSA-SHA256 验签 & 字节篡改检测
    signed = _sign_pdf_cms_rsa(_simple_pdf("Signed Contract Content 100000"))
    _, _, int_ok, sum_ok = inspect_pdf_objects(
        signed,
        signed,
        {"pages": [{"pageNumber": 1, "width": 595, "height": 842}]},
        {"pages": [{"pageNumber": 1, "width": 595, "height": 842}]},
        [{"relation": "one_to_one", "confident": True, "oldPage": 1, "newPage": 1}],
        identical_bytes=True,
    )
    assert int_ok == "verified"
    assert sum_ok["signatures"]["old"]["signatures"][0]["cryptoStatus"] == "CRYPTO_VALID"

    # 篡改 ByteRange 覆盖区间内 1 字节 -> CRYPTO_INVALID_DIGEST；签后追加未签名数据 -> POST_SIG_MODIFIED
    pos = signed.index(b"/MediaBox")
    flipped = bytearray(signed)
    flipped[pos + 1] = flipped[pos + 1] ^ 0x01
    diffs_tamper, _, int_tamper, sum_tamper = inspect_pdf_objects(
        signed,
        bytes(flipped),
        {"pages": [{"pageNumber": 1, "width": 595, "height": 842}]},
        {"pages": [{"pageNumber": 1, "width": 595, "height": 842}]},
        [{"relation": "one_to_one", "confident": True, "oldPage": 1, "newPage": 1}],
    )
    assert int_tamper == "failed"
    assert sum_tamper["signatures"]["new"]["signatures"][0]["cryptoStatus"] == "CRYPTO_INVALID_DIGEST"
    assert any((d.get("evidence") or {}).get("kind") == "digital_signature" for d in diffs_tamper)

    post_mod = signed + b"\n% post-signature incremental append %%EOF\n"
    _, _, int_post, sum_post = inspect_pdf_objects(
        post_mod,
        post_mod,
        {"pages": [{"pageNumber": 1, "width": 595, "height": 842}]},
        {"pages": [{"pageNumber": 1, "width": 595, "height": 842}]},
        [{"relation": "one_to_one", "confident": True, "oldPage": 1, "newPage": 1}],
        identical_bytes=True,
    )
    assert int_post == "failed"
    assert sum_post["signatures"]["old"]["postSigModified"] is True

    # 3) 真实国密 SM2/SM3 签章契约检查（若样本存在则验证诚实标注 UNSUPPORTED_GM_ALGORITHM）
    real_gm = Path(r"d:\Print-Platform\oldContracts\2026509234238988.pdf")
    if real_gm.is_file():
        gm_bytes = real_gm.read_bytes()
        with pymupdf.open(stream=gm_bytes, filetype="pdf") as gdoc:
            pages = [{"pageNumber": i + 1, "width": 708.7, "height": 498.9} for i in range(gdoc.page_count)]
        gm_diffs, _, gm_int, gm_sum = inspect_pdf_objects(
            gm_bytes, gm_bytes, {"pages": pages}, {"pages": pages}, [], identical_bytes=True
        )
        assert gm_diffs == []
        assert gm_int == "partial_gm"
        sigs = gm_sum["signatures"]["old"]["signatures"]
        assert len(sigs) >= 2
        assert all(s["isGm"] and s["byteRangeValid"] and s["cryptoStatus"] == "UNSUPPORTED_GM_ALGORITHM" for s in sigs)


# ---------------------------------------------------------------------------
# 三、P0-4：独立三维度评分、纯图页 Fail-Closed、records/batch_audit 契约同步
# ---------------------------------------------------------------------------
def test_p04_decoupled_scores_fail_closed_image_page_and_downstream_whitelists() -> None:
    # 1) 删除纯图页（无文字但有图像）必须判为 存在异常 / HAS_DIFFERENCES（不得静默放过）
    img_buf = io.BytesIO()
    Image.fromarray(np.full((120, 120, 3), 180, dtype=np.uint8), mode="RGB").save(img_buf, format="PNG")
    d1 = pymupdf.open()
    p1 = d1.new_page(width=595, height=842)
    p1.insert_text(pymupdf.Point(72, 100), "Page 1 Standard Cover Text", fontsize=12)
    p2 = d1.new_page(width=595, height=842)
    p2.insert_image(pymupdf.Rect(100, 150, 400, 450), stream=img_buf.getvalue())
    b_two = d1.tobytes()
    d1.close()

    d2 = pymupdf.open()
    p_only = d2.new_page(width=595, height=842)
    p_only.insert_text(pymupdf.Point(72, 100), "Page 1 Standard Cover Text", fontsize=12)
    b_one = d2.tobytes()
    d2.close()

    res_del_img = compare_pdf_bytes(b_two, b_one, task_id="R2-IMGPG", old_name="o.pdf", new_name="n.pdf")
    assert res_del_img["verdict"] == "存在异常"
    assert res_del_img["verdictCode"] == "HAS_DIFFERENCES"
    assert res_del_img["verdictReasons"]

    # 2) 验证三维度独立字段、heuristic_uncalibrated 标注与 records / batch_audit 白名单同步
    doc_a = _simple_pdf("Coverage Policy Clause 100000")
    doc_b = _simple_pdf("Coverage Policy Clause 200000")
    res = compare_pdf_bytes(doc_a, doc_b, task_id="R2-SCORES", old_name="o.pdf", new_name="n.pdf")
    assert res["verdictCode"] == "HAS_DIFFERENCES"
    assert res["rawEvidences"]
    assert isinstance(res["evidenceRelations"], list)
    assert res["summary"]["detectionConfidence"]["calibrationStatus"] == "heuristic_uncalibrated"
    assert "confidentPairRatio" in res["summary"]["alignmentConfidence"]
    assert "overallRatio" in res["summary"]["coverageCompleteness"]
    assert "pdfObjectAndIntegrity" in res["summary"]["comparisonScopes"]

    d0 = res["diffs"][0]
    assert d0["detectionConfidence"]["calibrationStatus"] == "heuristic_uncalibrated"
    assert "pageMatchScore" in d0["alignmentConfidence"]
    assert d0["evidenceIds"]

    # 验证 records._compare_diffs() 保留 Round 2 新增字段，且 batch_audit._SECTION_MAP 包含 pdf_object
    persisted = _compare_diffs(res["diffs"])
    assert len(persisted) == len(res["diffs"])
    assert persisted[0]["evidenceIds"] == d0["evidenceIds"]
    assert persisted[0]["detectionConfidence"]["calibrationStatus"] == "heuristic_uncalibrated"
    assert persisted[0]["alignmentConfidence"]["pageMatchScore"] == d0["alignmentConfidence"]["pageMatchScore"]
    assert _SECTION_MAP["pdf_object"] == "PDF 对象与电子签章"
