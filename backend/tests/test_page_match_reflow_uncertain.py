"""Regression tests for page-mapping pagination spillover, reflow verification,
running-header spillover isolation, and fail-closed duplicate-page guards.
"""

from __future__ import annotations

from app.services.pdf_compare.engine import _collect_uninspected_regions
from app.services.pdf_compare.extract import build_page_features
from app.services.pdf_compare.match import match_pages
from app.services.pdf_compare.normalize import normalize_text
from app.services.pdf_compare.reflow import diff_reflow_window, select_reflow_windows


def _make_page(
    pno: int,
    text: str,
    *,
    dhash: str = "",
    img_count: int = 0,
    width: float = 595.0,
    height: float = 842.0,
) -> dict:
    lines = [ln.strip() for ln in text.split("\n") if ln.strip()]
    blocks = []
    for idx, ln in enumerate(lines):
        norm = normalize_text(ln)
        if not norm:
            continue
        bbox = [50.0, 60.0 + idx * 16.0, 540.0, 74.0 + idx * 16.0]
        blocks.append(
            {
                "text": ln,
                "norm": norm,
                "bbox": bbox,
                "source": "native",
                "clauses": [
                    {
                        "text": ln,
                        "norm": norm,
                        "bbox": bbox,
                        "font": "SimSun",
                        "size": 10.0,
                        "color": 0,
                        "flags": 0,
                        "source": "native",
                    }
                ],
            }
        )
    raw = "\n".join(lines)
    norm = normalize_text(raw)
    page = {
        "pageNumber": pno,
        "width": width,
        "height": height,
        "rotation": 0,
        "rawText": raw,
        "lineText": raw,
        "normText": norm,
        "charCount": len(norm),
        "textExtractable": len(norm) > 0,
        "blocks": blocks,
        "tables": [],
        "images": [{"bbox": [20.0, 20.0, width - 20.0, height - 20.0]}] if img_count else [],
        "imageCount": img_count,
        "drawingCount": 0,
        "drawings": [],
        "pageVisualHash": dhash,
    }
    page["pageFeatures"] = build_page_features(page)
    return page


def test_partial_spillover_boundary_page_resolves_without_uncertain() -> None:
    """A tail page whose leading portion spilled onto the preceding page must align
    cleanly as a reflowSpillover one_to_one pair instead of emitting uncertain.
    """
    p1_text = (
        "投保人基本信息声明与签名栏位核对清单：投保人确认已阅读并理解全部投保须知内容，并同意按合同约定交纳保险费。"
        "第一项：投保人应如实告知被保险人健康状况、职业类别、财务收入及既往投保理赔记录，不得隐瞒或虚假陈述。"
        "第二项：本电子保单与纸质保单具有同等法律效力，合同自保险人同意承保、收取首期保险费并签发保险单次日零时起生效。"
        "第三项：犹豫期自投保人签收本合同之日起十五日内，犹豫期内申请解除合同的，保险人无息退还全部已交保险费。"
        "第四项：投保人可凭保单号及身份证明文件通过官方微信公众号、网上营业厅或全国统一客服热线查询保单权益。"
        "第五项：本合同保险期间内，投保人申请保单贷款的，贷款金额不得超过本合同当时现金价值扣除各项欠款后余额的百分之八十。"
        "第六项：投保人解除合同时，自本公司收到解除合同申请书时起，本合同终止，本公司自收到申请书之日起三十日内退还现金价值。"
        "第七项：被保险人发生保险事故后，投保人、被保险人或受益人应于知道保险事故发生之日起十日内通知本公司。"
    )
    spill_head = (
        "电子投保单特别约定第一款：本保单支持电子回执签收、线上保全变更及续期银行代扣授权服务，"
        "如投保人联系方式发生变动请于十个工作日内通知保险人办理变更登记手续以免影响保单权益通知送达。"
        "电子投保单特别约定第二款：保险人依法履行客户个人信息保密义务，未经书面授权不向无关第三方披露。"
        "电子投保单特别约定第三款：若投保人选择分期交纳保险费，应于每个保险费约定交纳日按时足额划转。"
    )
    spill_tail = (
        "电子投保单尾页签署声明：本人确认上述投保信息、健康告知及税收居民身份声明均真实完整有效，"
        "并已充分知悉投保流程、电子回执查验方式及客户服务渠道等全部说明内容。"
        "投保人签字确认日期与核对流水均按本页载明内容执行，特此声明。"
    )

    old_pages = [
        _make_page(1, p1_text),
        _make_page(2, spill_head + "\n" + spill_tail),
    ]
    new_pages = [
        _make_page(1, p1_text + "\n" + spill_head),
        _make_page(2, spill_tail),
    ]

    pairs = match_pages(old_pages, new_pages)
    assert all(p["relation"] != "uncertain" for p in pairs)
    p2 = [p for p in pairs if p["oldPage"] == 2][0]
    assert p2["relation"] == "one_to_one"
    assert p2["confident"] is True
    assert p2.get("reflowSpillover") is True

    windows = select_reflow_windows(old_pages, new_pages, pairs)
    assert len(windows) == 1
    assert windows[0]["oldPages"] == [1, 2]
    assert windows[0]["newPages"] == [1, 2]


def test_cascading_clause_reflow_disambiguates_adjacent_spillover_without_uncertain() -> None:
    """Continuous clause pagination drift (e.g. 6 pages reflowed to 7 pages) where
    the only close rival is immediately adjacent j±1 must resolve cleanly via adjacent spillover.
    """
    clauses = [
        f"第{i}条 保险条款专项约定内容编号K{i:02d}：被保险人于本合同有效期内发生约定的保险事故，"
        f"本公司将在核定后的十个工作日内按照第{i}项给付比例支付对应保险金并书面通知受益人。"
        for i in range(1, 31)
    ]
    old_pages = [_make_page(k + 1, "\n".join(clauses[k * 5 : (k + 1) * 5])) for k in range(6)]
    new_pages = []
    step = len(clauses) / 7.0
    for k in range(7):
        s = int(round(k * step))
        e = int(round((k + 1) * step))
        new_pages.append(_make_page(k + 1, "\n".join(clauses[s:e])))

    pairs_fwd = match_pages(old_pages, new_pages)
    pairs_rev = match_pages(new_pages, old_pages)
    assert all(p["relation"] != "uncertain" for p in pairs_fwd)
    assert all(p["relation"] != "uncertain" for p in pairs_rev)


def test_fail_closed_duplicate_template_pages_remain_uncertain() -> None:
    """Fail-Closed invariant: genuinely identical/duplicate adjacent pages without
    a unique anchor must remain uncertain rather than being falsely treated as spillover.
    """
    base = "本产品为分红型年金保险，投保人可选择一次性交清或分期交纳保险费。具体领取标准及给付条件按合同通用条款约定执行。"
    old_pages = [
        _make_page(1, "封面标题 个人保险合同首页 唯一锚点A10001"),
        _make_page(2, base + "此处为旧版独有的局部修订条款说明文字用于拉低单页匹配分值至零点七五左右。"),
        _make_page(3, "封底结语 客户服务热线 唯一锚点Z99999"),
    ]
    new_pages = [
        _make_page(1, "封面标题 个人保险合同首页 唯一锚点A10001"),
        _make_page(2, base),
        _make_page(3, base),
        _make_page(4, "封底结语 客户服务热线 唯一锚点Z99999"),
    ]
    pairs = match_pages(old_pages, new_pages)
    assert any(p["relation"] == "uncertain" and not p["confident"] for p in pairs)


def test_tail_pure_image_pages_align_when_page_counts_differ() -> None:
    """Pure-image tail pages (e.g. 客户须知 + 封底) with shifted page indices must
    align confidently via tail offset without emitting uncertain.
    """
    old_pages = [
        _make_page(1, "第一条 投保人与保险人订立个人人寿保险合同，保单号8808128327101488。"),
        _make_page(2, "", dhash="aaaaaaaaaaaaaaaa", img_count=1),
        _make_page(3, "", dhash="aaaaaaaaaaaaaaaa", img_count=1),
    ]
    new_pages = [
        _make_page(1, "第一条 投保人与保险人订立个人人寿保险合同，保单号8808128327101488。"),
        _make_page(2, "本页空白"),
        _make_page(3, "", dhash="aaaaaaaaaaaaaaaa", img_count=1),
        _make_page(4, "", dhash="aaaaaaaaaaaaaaaa", img_count=1),
    ]
    pairs = match_pages(old_pages, new_pages)
    assert all(p["relation"] != "uncertain" for p in pairs)


def test_reflow_does_not_flag_short_repeated_form_tokens_as_order_inverted() -> None:
    """Short repeated form labels (男/女/是/否/姓名：) inside a reflow window must not
    generate false orderInverted relocated_clause diffs, while genuine unique clause
    order swaps still emit relocated_clause (orderInverted=True) and substantive edits
    on swapped clauses still emit numeric/text diffs.
    """
    old_map = {
        1: _make_page(
            1,
            "\n".join(
                [
                    "投保人资料登记表标题行保持一致",
                    "姓名：",
                    "男",
                    "女",
                    "是",
                    "否",
                    "第二条 责任免除条款完整约定范围如下继续保持不变。",
                    "第三条 本合同效力中止期间不承担给付责任。",
                    "姓名：",
                    "男",
                    "否",
                ]
            ),
        )
    }
    new_map = {
        1: _make_page(
            1,
            "\n".join(
                [
                    "投保人资料登记表标题行保持一致",
                    "男",
                    "姓名：",
                    "否",
                    "女",
                    "是",
                    "第三条 本合同效力中止期间不承担给付责任。",
                    "第二条 责任免除条款完整约定范围如下继续保持不变。",
                    "男",
                    "姓名：",
                    "否",
                ]
            ),
        )
    }
    diffs, audit = diff_reflow_window(old_map, new_map, {"oldPages": [1], "newPages": [1], "pairIndices": [0]})
    reloc = [d for d in diffs if (d.get("evidence") or {}).get("kind") == "relocated_clause"]
    assert all(len(str(d.get("oldText") or "")) >= 10 for d in reloc)
    assert len(reloc) >= 1
    assert audit is not None and "reflowVerified" in audit


def test_running_headers_do_not_snowball_clean_pages_into_reflow_window() -> None:
    """A policy-number running header repeated on every page must not cause adjacent
    clean 1:1 pages to be absorbed into a reflow window.
    """
    header = "保险合同编号：8808128327101488"
    old_pages = [
        _make_page(1, f"{header}\n目录页唯一内容第一项与页码总览。"),
        _make_page(2, f"{header}\n保险单核心字段表格与主险信息概要。"),
        _make_page(3, f"{header}\n投保单第一部分：投保人详细声明文字甲。\n投保单第二部分：被保险人详细声明文字乙。"),
        _make_page(4, f"{header}\n投保单尾页签署声明丙。"),
    ]
    new_pages = [
        _make_page(1, f"{header}\n目录页唯一内容第一项与页码总览。"),
        _make_page(2, f"{header}\n保险单核心字段表格与主险信息概要。"),
        _make_page(3, f"{header}\n投保单第一部分：投保人详细声明文字甲。"),
        _make_page(4, f"{header}\n投保单第二部分：被保险人详细声明文字乙。\n投保单尾页签署声明丙。"),
    ]
    pairs = [
        {"relation": "one_to_one", "oldPage": 1, "newPage": 1, "oldPages": [1], "newPages": [1], "score": 1.0, "confident": True},
        {"relation": "one_to_one", "oldPage": 2, "newPage": 2, "oldPages": [2], "newPages": [2], "score": 1.0, "confident": True},
        {"relation": "one_to_one", "oldPage": 3, "newPage": 3, "oldPages": [3], "newPages": [3], "score": 0.65, "confident": True, "reflowSpillover": True},
        {"relation": "one_to_one", "oldPage": 4, "newPage": 4, "oldPages": [4], "newPages": [4], "score": 0.65, "confident": True, "reflowSpillover": True},
    ]
    windows = select_reflow_windows(old_pages, new_pages, pairs)
    assert len(windows) == 1
    assert windows[0]["oldPages"] == [3, 4]
    assert windows[0]["newPages"] == [3, 4]


def test_reflow_verified_uncertain_is_non_blocking_while_unverified_stays_blocking() -> None:
    """Engine uninspected-region reporting downgrades blocking ONLY when an uncertain
    pair is verified by Global Reflow; unverified uncertain & unreadable stay blocking.
    """
    doc = {"ok": True, "pages": [_make_page(1, "测试页一"), _make_page(2, "测试页二")]}
    pairs = [
        {"relation": "uncertain", "oldPage": 1, "newPage": 1, "oldPages": [1], "newPages": [1], "confident": False},
        {"relation": "uncertain", "oldPage": 2, "newPage": 2, "oldPages": [2], "newPages": [2], "confident": False},
    ]
    regions = _collect_uninspected_regions(
        doc,
        doc,
        pairs,
        "verified",
        reflow_audits=[{"oldPages": [1], "newPages": [1], "reflowVerified": True}],
    )
    align_regions = [r for r in regions if r["module"] == "alignment"]
    by_page = {r["oldPage"]: r["blocking"] for r in align_regions}
    assert by_page[1] is False
    assert by_page[2] is True
