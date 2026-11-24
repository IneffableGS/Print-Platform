"""第五阶段：标注样本上的 Precision / Recall / 关键字段准确率。"""

from __future__ import annotations

from dataclasses import dataclass

from app.services.pdf_compare.engine import compare_pdf_bytes
from tests.test_pdf_compare import _grid, _pdf


@dataclass
class Detection:
    key: str
    matched: bool


def _signals(result: dict) -> set[str]:
    found: set[str] = set()
    for item in result["diffs"]:
        evidence = item.get("evidence") or {}
        found.add(f"type:{item['diffType']}")
        if evidence.get("kind"):
            found.add(f"kind:{evidence['kind']}")
        if evidence.get("year"):
            found.add(f"year:{evidence['year']}")
        if evidence.get("oldRaw") and evidence.get("newRaw"):
            found.add(f"cell:{evidence['oldRaw']}->{evidence['newRaw']}")
        if item["diffType"] == "numeric":
            found.add(f"numeric:{item.get('oldText')}->{item.get('newText')}")
        if item["diffType"] == "qr":
            found.add(f"qr:{item.get('oldText')}->{item.get('newText')}")
    found.add(f"verdict:{result['verdict']}")
    return found


def _score(required: set[str], forbidden: set[str], found: set[str]) -> dict[str, float]:
    tp = len(required & found)
    fn = len(required - found)
    fp = len(forbidden & found)
    precision = tp / (tp + fp) if (tp + fp) else 1.0
    recall = tp / (tp + fn) if (tp + fn) else 1.0
    return {
        "tp": float(tp),
        "fp": float(fp),
        "fn": float(fn),
        "precision": precision,
        "recall": recall,
        "f1": (2 * precision * recall / (precision + recall)) if (precision + recall) else 0.0,
    }


CASES = [
    {
        "id": "amount-date",
        "old": lambda: _pdf(
            [[
                {"text": "Premium: 100000.00", "y": 80},
                {"text": "Effective 2026-09-18", "y": 120},
            ]]
        ),
        "new": lambda: _pdf(
            [[
                {"text": "Premium: 100100.00", "y": 80},
                {"text": "Effective 2026-10-01", "y": 120},
            ]]
        ),
        "must": {"type:numeric", "verdict:存在异常"},
        "must_not": {"type:table_data", "verdict:一致"},
        "critical": ["type:numeric"],
    },
    {
        "id": "cash-year-align",
        "old": lambda: _pdf([[*_grid(["保单年度", "现金价值"], [["1", "74804.00"], ["2", "83915.00"]])]]),
        "new": lambda: _pdf([[*_grid(["保单年度", "现金价值"], [["2", "83915.00"], ["1", "80000.00"]])]]),
        "must": {"type:table_data", "year:1", "cell:74804.00->80000.00", "verdict:存在异常"},
        "must_not": {"cell:83915.00->83915.00", "verdict:一致"},
        "critical": ["year:1", "cell:74804.00->80000.00"],
    },
    {
        "id": "row-order-only",
        "old": lambda: _pdf([[*_grid(["保单年度", "现金价值"], [["1", "74804.00"], ["2", "83915.00"]])]]),
        "new": lambda: _pdf([[*_grid(["保单年度", "现金价值"], [["2", "83915"], ["1", "74804"]])]]),
        "must": {"kind:row_order", "verdict:需复核"},
        "must_not": {"type:table_data", "verdict:存在异常", "verdict:一致"},
        "critical": ["kind:row_order"],
    },
    {
        "id": "image-content",
        "old": lambda: _pdf([[{"kind": "image", "rect": (80, 80, 180, 180), "color": (255, 0, 0)}]]),
        "new": lambda: _pdf([[{"kind": "image", "rect": (80, 80, 180, 180), "color": (0, 0, 255)}]]),
        "must": {"type:graphic", "verdict:存在异常"},
        "must_not": {"verdict:一致"},
        "critical": ["type:graphic"],
    },
]


def _identical_bytes() -> bytes:
    return _pdf([[{"text": "Policy No 2026155082668000"}, {"text": "Premium: 100000.00", "y": 120}]])


CASES.append(
    {
        "id": "identical-text",
        "old": _identical_bytes,
        "new": _identical_bytes,
        "same_bytes": True,
        "must": {"verdict:一致"},
        "must_not": {"type:numeric", "type:table_data", "type:graphic", "verdict:存在异常"},
        "critical": ["verdict:一致"],
    }
)


def test_corpus_precision_recall_and_critical_fields():
    totals = {"tp": 0.0, "fp": 0.0, "fn": 0.0}
    critical_hits = 0
    critical_total = 0
    reports = []
    for index, case in enumerate(CASES, start=1):
        old_bytes = case["old"]()
        new_bytes = old_bytes if case.get("same_bytes") else case["new"]()
        result = compare_pdf_bytes(
            old_bytes,
            new_bytes,
            task_id=f"PC-C{index:07X}",
            old_name=f"{case['id']}-old.pdf",
            new_name=f"{case['id']}-new.pdf",
        )
        found = _signals(result)
        score = _score(set(case["must"]), set(case["must_not"]), found)
        totals["tp"] += score["tp"]
        totals["fp"] += score["fp"]
        totals["fn"] += score["fn"]
        for key in case["critical"]:
            critical_total += 1
            if key in found:
                critical_hits += 1
        reports.append((case["id"], score, sorted(set(case["must"]) - found), sorted(set(case["must_not"]) & found)))
        assert score["fn"] == 0, f"{case['id']} missed {set(case['must']) - found}; found={sorted(found)}"
        assert score["fp"] == 0, f"{case['id']} false positives {set(case['must_not']) & found}"

    precision = totals["tp"] / (totals["tp"] + totals["fp"]) if (totals["tp"] + totals["fp"]) else 1.0
    recall = totals["tp"] / (totals["tp"] + totals["fn"]) if (totals["tp"] + totals["fn"]) else 1.0
    critical_acc = critical_hits / critical_total if critical_total else 1.0
    assert precision >= 0.95
    assert recall >= 0.95
    assert critical_acc >= 0.95
    # Keep the measured numbers visible in pytest -s output.
    print(
        {
            "precision": round(precision, 4),
            "recall": round(recall, 4),
            "falsePositiveRate": round(1 - precision, 4),
            "falseNegativeRate": round(1 - recall, 4),
            "criticalFieldAccuracy": round(critical_acc, 4),
            "cases": reports,
        }
    )
