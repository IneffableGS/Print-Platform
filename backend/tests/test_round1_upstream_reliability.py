"""Round 1 上游感知底座专项单元测试：性能缓存/大图/底图过滤 + P0-1 全局页面匹配 + P0-2 安全双通道视觉配准。"""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import pymupdf
from PIL import Image

from app.services.pdf_compare.engine import compare_pdf_bytes
from app.services.pdf_compare.extract import extract_document
from app.services.pdf_compare.graphics import extract_images, get_page_image_rects_fast
from app.services.pdf_compare.match import match_pages, match_pages_legacy
from app.services.pdf_compare.ocr_qr import _merge_uncovered_boxes, _normalize_rec_crop, _split_wide_crop
from app.services.pdf_compare.session import DocumentSession
from app.services.pdf_compare.visual import _register_with_audit, compare_visual


def _make_text_pdf(pages_spec: list[list[tuple[str, float, float]]]) -> bytes:
    """构建轻量带坐标英文/数字测试 PDF。"""
    doc = pymupdf.open()
    try:
        for items in pages_spec:
            page = doc.new_page(width=595, height=842)
            for txt, x, y in items:
                if txt:
                    page.insert_text(pymupdf.Point(x, y), txt, fontname="helv", fontsize=11)
        return doc.tobytes()
    finally:
        doc.close()


def _pattern_png(seed: int, size: int = 128, *, modify_patch: bool = False) -> bytes:
    rng = np.random.default_rng(seed)
    arr = np.full((size, size, 3), 255, dtype=np.uint8)
    for k in range(6):
        x0, y0 = int(rng.integers(8, size - 36)), int(rng.integers(8, size - 36))
        color = tuple(int(c) for c in rng.integers(15, 190, size=3))
        arr[y0 : y0 + 20, x0 : x0 + 28] = color
    if modify_patch:
        arr[14:38, 80:112] = (200, 20, 20)
    buf = io.BytesIO()
    Image.fromarray(arr, mode="RGB").save(buf, format="PNG")
    return buf.getvalue()


# ---------------------------------------------------------------------------
# 一、性能治理专项测试：有界缓存、dHash 复用、>4MP 大图拦截、重复模板底图过滤
# ---------------------------------------------------------------------------
def test_session_bounded_byte_cache_and_dhash_reuse() -> None:
    pdf_bytes = _make_text_pdf(
        [[(f"Policy Clause {i} Unique Token {1000 + i}", 72, 100)] for i in range(6)]
    )
    # 设定 3MB 字节上限，72 DPI RGB 页图约 1.5MB，最多只能常驻约 2 张
    with DocumentSession(pdf_bytes, max_cached_renders=16, max_cached_bytes=3 * 1024 * 1024) as sess:
        for pno in range(1, 6):
            _ = sess.render_page(pno, 72)
        assert sess._cached_bytes <= 3 * 1024 * 1024
        assert len(sess._render_cache) <= 2
        # render_dhash 复用单打开句柄，不污染 render_cache，也不递增 render_count
        rc_before = sess.render_count
        h3 = sess.render_dhash(3, 72)
        h3_again = sess.render_dhash(3, 72)
        assert len(h3) == 16 and h3 == h3_again
        assert sess.render_count == rc_before
        assert sess.open_count == 1


def test_large_embedded_image_over_4mp_safe_downsample_and_diff() -> None:
    # 构建 2500x2000 (5MP > 4MP 阈值) 的高分辨率大图嵌入页，验证走安全降采样并可检出同位修改
    def _build_large_img_pdf(patch: bool) -> bytes:
        arr = np.full((2000, 2500, 3), 245, dtype=np.uint8)
        arr[300:700, 400:1100] = (30, 80, 180)
        if patch:
            arr[1100:1500, 1200:1800] = (210, 30, 30)
        buf = io.BytesIO()
        Image.fromarray(arr, mode="RGB").save(buf, format="PNG")
        doc = pymupdf.open()
        page = doc.new_page(width=595, height=842)
        page.insert_image(pymupdf.Rect(50, 80, 545, 500), stream=buf.getvalue())
        raw = doc.tobytes()
        doc.close()
        return raw

    old_b = _build_large_img_pdf(False)
    new_b = _build_large_img_pdf(True)
    ext_old = extract_document(old_b)
    assert ext_old["pages"][0]["images"][0]["width"] == 2500
    assert ext_old["pages"][0]["images"][0]["height"] == 2000
    assert ext_old["pages"][0]["images"][0]["thumb"].shape == (128, 128, 3)

    res = compare_pdf_bytes(old_b, new_b, task_id="R1-LRG01", old_name="o.pdf", new_name="n.pdf")
    assert res["verdict"] == "存在异常"
    assert any(d["diffType"] == "graphic" for d in res["diffs"])


def test_repeated_template_background_filtered_without_breaking_real_hybrid_ocr() -> None:
    # 构造 5 页带全页模板底纹图 + 原生段落文字的文档，不应误触发 needsHybridOcr
    bg_arr = np.full((300, 220, 3), 252, dtype=np.uint8)
    bg_arr[10:290, 10:210] = (248, 249, 252)
    bg_buf = io.BytesIO()
    Image.fromarray(bg_arr, mode="RGB").save(bg_buf, format="PNG")
    bg_bytes = bg_buf.getvalue()

    doc = pymupdf.open()
    for idx in range(5):
        p = doc.new_page(width=595, height=842)
        p.insert_image(pymupdf.Rect(0, 0, 595, 842), stream=bg_bytes)
        p.insert_text(pymupdf.Point(72, 120), f"Article {idx + 1}.1 Coverage Terms Body Line One.", fontname="helv", fontsize=11)
        p.insert_text(pymupdf.Point(72, 620), f"Footer Standard Clause Version {idx + 1}.", fontname="helv", fontsize=10)
    raw_bg = doc.tobytes()
    doc.close()

    ext_bg = extract_document(raw_bg)
    assert all(p["repeatedBgXrefs"] for p in ext_bg["pages"])
    assert all(p["needsHybridOcr"] is False for p in ext_bg["pages"])

    # 单页局部未覆盖大扫描图 + 底部页脚，仍必须精确触发 needsHybridOcr=True
    scan_arr = np.full((340, 420, 3), 255, dtype=np.uint8)
    scan_arr[40:260, 40:380] = (220, 220, 220)
    scan_buf = io.BytesIO()
    Image.fromarray(scan_arr, mode="RGB").save(scan_buf, format="PNG")
    d2 = pymupdf.open()
    p2 = d2.new_page(width=595, height=842)
    p2.insert_image(pymupdf.Rect(45, 70, 550, 470), stream=scan_buf.getvalue())
    p2.insert_text(pymupdf.Point(72, 760), "Footer Page 1 Only", fontname="helv", fontsize=10)
    raw_hyb = d2.tobytes()
    d2.close()
    ext_hyb = extract_document(raw_hyb)
    assert ext_hyb["pages"][0]["needsHybridOcr"] is True


# ---------------------------------------------------------------------------
# 二、P0-1 全局页面匹配全场景测试（7 类边界）
# ---------------------------------------------------------------------------
def test_p01_insert_cascade_shift_outperforms_legacy() -> None:
    # 制造真实插页后长文档平移（新版 P2/P3 插入 2 页附则，导致旧 P2..P10 整体后移 +2）
    old_specs = [
        [(f"Clause {i}.10 Unique Anchor REF-{8000 + i} Policy Term Body Text.", 72, 100),
         (f"Secondary Benefit Clause Paragraph {i} Detail Line End.", 72, 160)]
        for i in range(1, 11)
    ]
    new_specs = (
        [old_specs[0]]
        + [[(f"Inserted Rider Page X{k} Special Addendum Text.", 72, 100)] for k in (1, 2)]
        + old_specs[1:]
    )
    old_doc = extract_document(_make_text_pdf(old_specs))
    new_doc = extract_document(_make_text_pdf(new_specs))

    pairs = match_pages(old_doc["pages"], new_doc["pages"])
    legacy_pairs = match_pages_legacy(old_doc["pages"], new_doc["pages"])
    assert len(legacy_pairs) >= 1  # 验证兼容旧接口保留可用

    mapped_1_to_1 = {
        (p["oldPage"], p["newPage"])
        for p in pairs
        if p["relation"] == "one_to_one" and p["confident"]
    }
    expected = {(1, 1)} | {(i, i + 2) for i in range(2, 11)}
    assert expected <= mapped_1_to_1
    added = {p["newPage"] for p in pairs if p["relation"] == "added"}
    assert added == {2, 3}


def test_p01_delete_insert_split_merge_and_reordered_anchors() -> None:
    # 1) 删页 (1:0) + 插页 (0:1)
    p1 = [("Article 1.1 Policy Holder Declaration REF-110001", 72, 100)]
    p2 = [("Article 2.2 Waiting Period Covenant REF-220002", 72, 100)]
    p3 = [("Article 3.3 Exclusions Schedule REF-330003", 72, 100)]
    p_ins = [("Article 9.9 Newly Added COVID Endorsement REF-990009", 72, 100)]

    d_old_del = extract_document(_make_text_pdf([p1, p2, p3]))
    d_new_del = extract_document(_make_text_pdf([p1, p3]))
    del_res = match_pages(d_old_del["pages"], d_new_del["pages"])
    assert any(p["relation"] == "missing" and p["oldPage"] == 2 for p in del_res)

    d_new_ins = extract_document(_make_text_pdf([p1, p_ins, p2, p3]))
    ins_res = match_pages(d_old_del["pages"], d_new_ins["pages"])
    assert any(p["relation"] == "added" and p["newPage"] == 2 for p in ins_res)

    # 2) 1:2 拆页与 2:1 合页
    half_a = "Clause 4.1 First Half Cash Value Coverage Terms REF-4401 " * 2
    half_b = "Clause 4.2 Second Half Surrender Calculation Detail REF-4402 " * 2
    old_split = extract_document(_make_text_pdf([[(half_a, 72, 100), (half_b, 72, 160)]]))
    new_split = extract_document(_make_text_pdf([[(half_a, 72, 100)], [(half_b, 72, 100)]]))
    split_res = match_pages(old_split["pages"], new_split["pages"])
    assert any(
        p["relation"] == "split_candidate" and p["oldPages"] == [1] and p["newPages"] == [1, 2]
        for p in split_res
    )

    merge_res = match_pages(new_split["pages"], old_split["pages"])
    assert any(
        p["relation"] == "merge_candidate" and p["oldPages"] == [1, 2] and p["newPages"] == [1]
        for p in merge_res
    )

    # 3) 唯一锚点验证非单调页面重排
    res_reorder = compare_pdf_bytes(
        _make_text_pdf([p1, p2, p3]),
        _make_text_pdf([p1, p3, p2]),
        task_id="R1-REORD1",
        old_name="o.pdf",
        new_name="n.pdf",
    )
    reord_map = {
        (p["oldPage"], p["newPage"])
        for p in res_reorder["pageMatches"]
        if p["relation"] == "one_to_one" and p["confident"]
    }
    assert reord_map == {(1, 1), (2, 3), (3, 2)}
    assert any((d.get("evidence") or {}).get("kind") == "reordered" for d in res_reorder["diffs"])


def test_p01_blank_and_asset_insert_never_blindly_locked_by_index() -> None:
    # 空白页前置插页：旧 [Blank, Text] vs 新 [Blank, Blank, Text]，多出的空白页必须标 added 而非强锁 i==i
    t_body = [("Article 5.5 Main Insurance Text Block REF-550055", 72, 100)]
    old_b = extract_document(_make_text_pdf([[], t_body]))
    new_b = extract_document(_make_text_pdf([[], [], t_body]))
    b_res = match_pages(old_b["pages"], new_b["pages"])
    assert any(p["relation"] == "added" for p in b_res)
    assert any(p["relation"] == "one_to_one" and p["oldPage"] == 2 and p["newPage"] == 3 for p in b_res)

    # 无字资产页插页：旧 [ImgA, ImgB] vs 新 [ImgX, ImgA, ImgB]，禁止把 ImgA(old 1) 强配到 ImgX(new 1)
    img_a = _pattern_png(101)
    img_b = _pattern_png(202)
    img_x = _pattern_png(303)

    def _asset_pdf(imgs: list[bytes]) -> bytes:
        doc = pymupdf.open()
        for raw in imgs:
            pg = doc.new_page(width=595, height=842)
            pg.insert_image(pymupdf.Rect(60, 80, 535, 760), stream=raw)
        data = doc.tobytes()
        doc.close()
        return data

    d_old_a = extract_document(_asset_pdf([img_a, img_b]))
    d_new_a = extract_document(_asset_pdf([img_x, img_a, img_b]))
    a_res = match_pages(d_old_a["pages"], d_new_a["pages"])
    confident_pairs = {
        (p["oldPage"], p["newPage"]) for p in a_res if p["relation"] == "one_to_one" and p["confident"]
    }
    assert (1, 2) in confident_pairs and (2, 3) in confident_pairs
    assert any(p["relation"] == "added" and p["newPage"] == 1 for p in a_res)


def test_p01_ambiguous_pages_emit_explicit_uncertain_with_candidates() -> None:
    # 两页高度模板同构但内部关键比例不同且均无独有锚点、发生交错时，应拒绝强配并输出 uncertain + topCandidates
    common = "Benefit Schedule Annual Limit Standard Policy Provision Group Coverage " * 3
    old_p1 = [(common + "Level X", 72, 100)]
    old_p2 = [(common + "Level Y", 72, 100)]
    new_p1 = [(common + "Level Z", 72, 100)]
    new_p2 = [(common + "Level W", 72, 100)]
    d_old = extract_document(_make_text_pdf([old_p1, old_p2]))
    d_new = extract_document(_make_text_pdf([new_p1, new_p2]))
    res = match_pages(d_old["pages"], d_new["pages"])
    uncertains = [p for p in res if p["relation"] == "uncertain"]
    assert len(uncertains) >= 1
    first = uncertains[0]
    assert first["confident"] is False and first["needsReview"] is True
    assert "featureScores" in first and "topCandidates" in first and len(first["topCandidates"]) >= 2


# ---------------------------------------------------------------------------
# 三、P0-2 安全双通道视觉配准全场景测试（4 类边界）
# ---------------------------------------------------------------------------
def _make_textured_scan_pdf(*, shift_dx_pt: float = 0.0, shift_dy_pt: float = 0.0, rot_deg: float = 0.0, tamper_box: tuple[int, int, int, int] | None = None) -> bytes:
    """生成带丰富纹理/边框/可旋转偏移与可控局部篡改的纯图像扫描 PDF。"""
    src = pymupdf.open()
    pg = src.new_page(width=595, height=842)
    pg.draw_rect(pymupdf.Rect(50, 50, 545, 790), color=(0, 0, 0), width=2)
    pg.draw_rect(pymupdf.Rect(70, 90, 520, 300), color=(0, 0, 0), width=1.5)
    for row in range(10):
        pg.insert_text(
            pymupdf.Point(80, 120 + row * 55),
            f"Scanned Contract Clause {row + 1:02d} Sum Insured RMB 100,000.00 REF-{9000 + row}",
            fontname="helv",
            fontsize=12,
        )
    pix = pg.get_pixmap(matrix=pymupdf.Matrix(2.0, 2.0), alpha=False)
    src.close()
    arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, 3).copy()
    if tamper_box is not None:
        tx0, ty0, tx1, ty1 = tamper_box
        arr[ty0:ty1, tx0:tx1] = (20, 20, 220)
    h, w = arr.shape[:2]
    mat = cv2.getRotationMatrix2D((w / 2.0, h / 2.0), rot_deg, 1.0)
    mat[0, 2] += shift_dx_pt * 2.0
    mat[1, 2] += shift_dy_pt * 2.0
    warped = cv2.warpAffine(arr, mat, (w, h), borderMode=cv2.BORDER_CONSTANT, borderValue=(255, 255, 255))

    out = pymupdf.open()
    p = out.new_page(width=595, height=842)
    p.insert_image(pymupdf.Rect(0, 0, 595, 842), pixmap=pymupdf.Pixmap(pymupdf.csRGB, w, h, warped.tobytes(), False))
    raw = out.tobytes()
    out.close()
    return raw


def test_p02_dual_channel_preserves_shift_and_catches_tamper_simultaneously() -> None:
    # 扫描页同时存在整体 12pt 平移 + (420, 520) 处印章/方框篡改：
    # Original Channel 必须保留 visual_shift，Registered Channel 必须独立检出 visual_content！
    old_b = _make_textured_scan_pdf()
    new_b = _make_textured_scan_pdf(shift_dx_pt=12.0, shift_dy_pt=10.0, tamper_box=(820, 1020, 900, 1100))
    old_doc = extract_document(old_b)
    new_doc = extract_document(new_b)
    pairs = [{"relation": "one_to_one", "oldPage": 1, "newPage": 1, "oldPages": [1], "newPages": [1], "confident": True}]
    v_diffs, v_pages, state = compare_visual(old_b, new_b, old_doc["pages"], new_doc["pages"], pairs, None)

    assert state == "verified"
    assert len(v_pages) == 1
    assert v_pages[0]["registrationAudit"]["accepted"] is True
    channels = {(d.get("evidence") or {}).get("channel") for d in v_diffs}
    assert {"original", "registered"} <= channels


def test_p02_rotated_affine_bbox_forward_mask_and_inverse_mapping_accuracy() -> None:
    # 旋转 3.5° 扫描页中，右侧空白区 (480, 530) 发生篡改；验证 newBBoxPdf 逆仿射变换精确落回新页旋转后位置（误差 < 6pt）
    old_b = _make_textured_scan_pdf()
    new_b = _make_textured_scan_pdf(rot_deg=3.5, tamper_box=(920, 1020, 1000, 1100))
    old_doc = extract_document(old_b)
    new_doc = extract_document(new_b)
    pairs = [{"relation": "one_to_one", "oldPage": 1, "newPage": 1, "oldPages": [1], "newPages": [1], "confident": True}]
    v_diffs, vp, _st = compare_visual(old_b, new_b, old_doc["pages"], new_doc["pages"], pairs, None)

    assert vp[0]["registrationAudit"]["accepted"] is True
    assert abs(vp[0]["rotationDeg"]) >= 2.5
    graphic_diffs = [d for d in v_diffs if d["diffType"] == "graphic"]
    assert graphic_diffs

    # 定位覆盖真实篡改中心 (480pt, 530pt) 的检出框
    target = min(
        graphic_diffs,
        key=lambda d: abs(((d["oldBBoxPdf"]["x0"] + d["oldBBoxPdf"]["x1"]) / 2.0) - 480.0)
        + abs(((d["oldBBoxPdf"]["y0"] + d["oldBBoxPdf"]["y1"]) / 2.0) - 530.0),
    )
    old_cx = (target["oldBBoxPdf"]["x0"] + target["oldBBoxPdf"]["x1"]) / 2.0
    old_cy = (target["oldBBoxPdf"]["y0"] + target["oldBBoxPdf"]["y1"]) / 2.0
    assert abs(old_cx - 480.0) < 12.0 and abs(old_cy - 530.0) < 12.0

    # OpenCV getRotationMatrix2D 正角逆时针（Y 向下图像里为视觉逆时针）：p_rot = M * p_old
    rad = np.radians(3.5)
    cx_p, cy_p = 595.0 / 2.0, 842.0 / 2.0
    expected_new_x = cx_p + (old_cx - cx_p) * np.cos(rad) + (old_cy - cy_p) * np.sin(rad)
    expected_new_y = cy_p - (old_cx - cx_p) * np.sin(rad) + (old_cy - cy_p) * np.cos(rad)
    new_cx = (target["newBBoxPdf"]["x0"] + target["newBBoxPdf"]["x1"]) / 2.0
    new_cy = (target["newBBoxPdf"]["y0"] + target["newBBoxPdf"]["y1"]) / 2.0
    assert abs(new_cx - expected_new_x) < 6.0 and abs(new_cy - expected_new_y) < 6.0

    # 验证 explained_new 传递所有旋转后框可以精确前向仿射屏蔽不再复报
    exp = {
        (1, 1): (
            [],
            [
                [d["newBBoxPdf"]["x0"], d["newBBoxPdf"]["y0"], d["newBBoxPdf"]["x1"], d["newBBoxPdf"]["y1"]]
                for d in graphic_diffs
            ],
        )
    }
    v_diffs_masked, _vp2, _st2 = compare_visual(
        old_b, new_b, old_doc["pages"], new_doc["pages"], pairs, None, explained_boxes=exp
    )
    assert not any(d["diffType"] == "graphic" for d in v_diffs_masked)


def test_p02_slight_shift_with_localized_tamper_not_short_circuited() -> None:
    # 存在 layout 差异 + 2pt 轻微偏移时，仍必须检出局部小印章/小高对比块（不准被 page_has_layout_shift 一刀切屏蔽）
    old_b = _make_textured_scan_pdf()
    new_b = _make_textured_scan_pdf(shift_dx_pt=2.5, shift_dy_pt=2.0, tamper_box=(820, 1020, 865, 1065))
    old_doc = extract_document(old_b)
    new_doc = extract_document(new_b)
    pairs = [{"relation": "one_to_one", "oldPage": 1, "newPage": 1, "oldPages": [1], "newPages": [1], "confident": True}]
    fake_layout_diff = [{"diffType": "layout", "oldPage": 1, "newPage": 1, "method": "pymupdf-text-block"}]
    v_diffs, _vp, _st = compare_visual(
        old_b,
        new_b,
        old_doc["pages"],
        new_doc["pages"],
        pairs,
        None,
        structural_diffs=fake_layout_diff,
    )
    assert any(d["diffType"] == "graphic" for d in v_diffs)


def test_p02_policy_strict_fallback_and_adversarial_quadrant_rejection() -> None:
    # 1) 纯原生数字页默认使用 Strict 策略，记录回退审计，不做几何形变掩盖位置变化
    b1 = _make_text_pdf([[("Original Position Token AAA", 72, 120), ("Second Block BBB", 72, 260)]])
    b2 = _make_text_pdf([[("Original Position Token AAA", 110, 165), ("Second Block BBB", 110, 305)]])
    d1, d2 = extract_document(b1), extract_document(b2)
    pairs = [{"relation": "one_to_one", "oldPage": 1, "newPage": 1, "oldPages": [1], "newPages": [1], "confident": True}]
    _vd, vp, _st = compare_visual(b1, b2, d1["pages"], d2["pages"], pairs, None)
    audit = vp[0]["registrationAudit"]
    assert audit["policy"] == "strict"
    assert audit["accepted"] is False
    assert audit["fallbackReason"] == "strict_native_digital_policy"

    # 2) 单象限局部高度干扰欺骗变换测试：左上象限放密集二维码/角点，将其移动到另一象限试图欺骗 RANSAC 整页仿射
    img_left = np.full((600, 440, 3), 255, dtype=np.uint8)
    cv2.rectangle(img_left, (40, 420), (390, 560), (0, 0, 0), 3)
    rng = np.random.default_rng(7)
    for _ in range(40):
        px, py = int(rng.integers(25, 160)), int(rng.integers(25, 180))
        cv2.circle(img_left, (px, py), 4, (0, 0, 0), -1)
    img_right = np.full((600, 440, 3), 255, dtype=np.uint8)
    cv2.rectangle(img_right, (40, 420), (390, 560), (0, 0, 0), 3)
    # 仅右上角一处单独旋转欺骗点群
    img_right[20:200, 240:420] = cv2.rotate(img_left[20:200, 20:200], cv2.ROTATE_90_CLOCKWISE)

    aligned, _mat, dx, dy, rot, _sc, audit_fake = _register_with_audit(img_left, img_right, policy="conservative")
    assert audit_fake["accepted"] is False
    assert audit_fake["fallbackReason"] != ""
    assert dx == 0.0 and dy == 0.0 and rot == 0.0
    assert aligned.shape == img_left.shape


def test_fast_image_rects_and_raw_stream_hash_match_pymupdf() -> None:
    # 验证 O(1) 图像位置映射对多图（含同尺寸不同 xref、同一 xref 多次绘制与 >4MP 大图）与 PyMuPDF 原生结果完全一致
    img_small_a = _pattern_png(11, size=140)
    img_small_b = _pattern_png(22, size=140, modify_patch=True)
    big_arr = np.full((2100, 2100, 3), 240, dtype=np.uint8)
    big_arr[300:700, 300:900] = (20, 90, 170)
    big_buf = io.BytesIO()
    Image.fromarray(big_arr, mode="RGB").save(big_buf, format="PNG")

    doc = pymupdf.open()
    pg = doc.new_page(width=595, height=842)
    pg.insert_image(pymupdf.Rect(40, 40, 180, 180), stream=img_small_a)
    pg.insert_image(pymupdf.Rect(220, 40, 360, 180), stream=img_small_b)
    pg.insert_image(pymupdf.Rect(40, 220, 555, 780), stream=big_buf.getvalue())
    pdf_bytes = doc.tobytes()
    doc.close()

    with pymupdf.open(stream=pdf_bytes, filetype="pdf") as check_doc:
        check_page = check_doc[0]
        raw_size_cache: dict[int, int] = {}
        images, rects_by_xref = get_page_image_rects_fast(check_page, check_doc, raw_size_cache=raw_size_cache)
        assert len(images) == 3
        for info in images:
            xr = int(info[0])
            expected = [tuple(round(v, 2) for v in (r.x0, r.y0, r.x1, r.y1)) for r in check_page.get_image_rects(xr)]
            actual = [tuple(round(v, 2) for v in (r.x0, r.y0, r.x1, r.y1)) for r in rects_by_xref[xr]]
            assert actual == expected

        extracted = extract_images(
            check_page,
            check_doc,
            precomputed_rects=rects_by_xref,
            raw_size_cache=raw_size_cache,
        )
        big_items = [it for it in extracted if it["width"] == 2100 and it["height"] == 2100]
        assert len(big_items) == 1
        assert len(big_items[0]["sha256"]) == 64
        assert big_items[0]["thumb"].shape == (128, 128, 3)


def test_ocr_wide_crop_split_and_overlapping_roi_merge() -> None:
    # 1) 验证超宽文本行按最小墨迹字缝切分（不在黑色笔画中段切断）
    crop = np.full((24, 1000, 3), 255, dtype=np.uint8)
    for x in range(20, 960, 40):
        crop[4:20, x : x + 22] = (0, 0, 0)  # 字宽 22px，字缝为 [x+22 .. x+40]
    parts = _split_wide_crop(crop, max_wh=24.0)
    assert len(parts) >= 2
    assert sum(p.shape[1] for p in parts) == crop.shape[1]
    # 切缝边界列应当处于纯白空白间隙，不应截断黑色笔画
    offset = 0
    for p in parts[:-1]:
        offset += p.shape[1]
        assert float(crop[:, offset].mean()) >= 250.0

    # 2) 验证三档纵横比桶精确固定输出形状 (48, 384/768/1152)
    b1, c1 = _normalize_rec_crop(np.full((24, 120, 3), 255, dtype=np.uint8))
    b2, c2 = _normalize_rec_crop(np.full((24, 300, 3), 255, dtype=np.uint8))
    b3, c3 = _normalize_rec_crop(np.full((24, 520, 3), 255, dtype=np.uint8))
    assert (b1, c1.shape) == (8.0, (48, 384, 3))
    assert (b2, c2.shape) == (16.0, (48, 768, 3))
    assert (b3, c3.shape) == (24.0, (48, 1152, 3))

    # 3) 验证重叠局部框合并，以及全页覆盖 >=75% 时回退整页单次 OCR（返回空）
    partial = _merge_uncovered_boxes(
        [[40, 60, 260, 260], [200, 100, 420, 300], [450, 500, 540, 620]],
        595.0,
        842.0,
    )
    assert len(partial) == 2
    assert partial[0] == [40.0, 60.0, 420.0, 300.0]

    full_overlap = _merge_uncovered_boxes(
        [[0, 0, 595, 842], [10, 20, 580, 820]],
        595.0,
        842.0,
    )
    assert full_overlap == []
