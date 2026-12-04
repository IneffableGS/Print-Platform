"""Regression: 交费方式/保险期间/身故受益人 extraction on real 瑞众福临门 policy layouts."""

from __future__ import annotations

from app.services.doc_policies.policy_contract import extract_policy_core_checks

OLD_PAGES = [
    (5, "保险合同编号：8808128327101488\n身故保险金受益人： 法定受益人\n"),
    (
        6,
        "险种名称 每期保险费 保险期间 交费年期 交费频率\n"
        "份数/档次\n"
        "瑞众福临门（少儿3.0版）年金保 RMB1345.10 RMB10000.00 终身至18周岁年交\n",
    ),
]
NEW_PAGES = [
    (
        5,
        "投保单号：2010011009202800 合同成立日：2026年12月02日交费频率：年交\n"
        "生存保险金受益人： 陈小八 受益比例：100%\n"
        "身故保险金受益人： 法定受益人\n",
    ),
    (
        6,
        "险种名称 每期保险费 保险期间 交费年期\n"
        "瑞众福临门（少儿3.0版）年金保险（分红型） RMB1345.10 RMB10000.00 终身至18周岁\n",
    ),
]


def _by_key(old, new):
    checks, *_ = extract_policy_core_checks(policy_no="", old_pages=old, new_pages=new)
    return {c["fieldKey"]: c for c in checks}


def test_glued_plan_table_row_and_survival_beneficiary_do_not_cause_false_diffs():
    checks = _by_key(OLD_PAGES, NEW_PAGES)

    assert checks["PayIntv"]["oldPdfValue"] == "年交"
    assert checks["PayIntv"]["newPdfValue"] == "年交"
    assert checks["PayIntv"]["status"] == "MATCH"

    assert checks["Years"]["oldPdfValue"] == "终身"
    assert checks["Years"]["newPdfValue"] == "终身"
    assert checks["Years"]["status"] == "MATCH"

    assert checks["BnfNames"]["oldPdfValue"] == "法定受益人"
    assert checks["BnfNames"]["newPdfValue"] == "法定受益人"
    assert checks["BnfNames"]["status"] == "MATCH"


def test_real_beneficiary_difference_is_still_reported():
    old = [(1, "生存保险金受益人： 陈小八 受益比例：100%\n身故保险金受益人： 陈小八\n")]
    new = [(1, "生存保险金受益人： 陈小八 受益比例：100%\n身故保险金受益人： 法定受益人\n")]
    checks = _by_key(old, new)
    assert checks["BnfNames"]["oldPdfValue"] == "陈小八"
    assert checks["BnfNames"]["status"] == "NEW_PLATFORM_ERR"
