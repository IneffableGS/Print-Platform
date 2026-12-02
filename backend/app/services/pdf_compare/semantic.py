from __future__ import annotations

import json
import logging
import re
from typing import Any, Protocol

from app.services.pdf_compare.normalize import tokens_differ

logger = logging.getLogger(__name__)

_NUM_TOKEN = re.compile(r"(?<!\d)\d+(?:,\d{3})*(?:\.\d+)?(?!\d)")
_PROTECTED_TYPES = {"numeric", "table_data", "qr", "page_structure"}


class SemanticVerifier(Protocol):
    name: str

    def verify_diff(self, diff: dict[str, Any]) -> dict[str, Any]:
        ...


class ModelSceneSemanticVerifier:
    name = "GLM-5.3-Flash"

    def verify_diff(self, diff: dict[str, Any]) -> dict[str, Any]:
        from app.services import model_scene

        if not model_scene.configured():
            return {}
        payload = {
            "diffType": diff.get("diffType"),
            "oldPage": diff.get("oldPage"),
            "newPage": diff.get("newPage"),
            "oldText": str(diff.get("oldText") or "")[:600],
            "newText": str(diff.get("newText") or "")[:600],
        }
        from app.prompts import render
        from app.services.vision import _parse_json

        rendered = render(
            "semantic_diff",
            payload=json.dumps(payload, ensure_ascii=False),
        )
        try:
            raw = model_scene.complete(
                "",
                [{"type": "text", "text": rendered.body}],
                task="audit",
                title=rendered.title,
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("semantic verify call failed: %s", exc)
            return {}
        try:
            parsed = _parse_json(raw)
            if isinstance(parsed, dict):
                return parsed
        except Exception as exc:  # noqa: BLE001
            logger.warning("semantic verify parse failed: %s", exc)
        return {}


def apply_calibrated_confidence(
    diffs: list[dict[str, Any]],
    old_pages: list[dict[str, Any]],
    new_pages: list[dict[str, Any]],
    pairs: list[dict[str, Any]],
) -> None:
    """
    P0-4 独立检测置信度与对齐可信度拆解：
    - detectionConfidence 仅衡量检测器本身与底层文本/视觉证据质量，诚实标注 heuristic_uncalibrated；
    - alignmentConfidence 独立记录页面与区域对齐可靠度，禁止再用 0.45/0.30/0.25 单一标量混合覆写。
    """
    old_map = {int(p["pageNumber"]): p for p in old_pages}
    new_map = {int(p["pageNumber"]): p for p in new_pages}
    pair_info_map: dict[tuple[int | None, int | None], dict[str, Any]] = {}
    for pair in pairs:
        op = pair.get("oldPage")
        np_no = pair.get("newPage")
        raw_score = pair.get("score")
        rel = str(pair.get("relation") or "uncertain")
        conf = bool(pair.get("confident"))
        if raw_score is not None:
            sc = float(raw_score)
        elif rel == "one_to_one" and conf:
            sc = 0.92
        else:
            sc = 0.72
        pair_info_map[(op, np_no)] = {"score": sc, "relation": rel, "confident": conf}

    for diff in diffs:
        old_p = old_map.get(diff.get("oldPage")) if diff.get("oldPage") else None
        new_p = new_map.get(diff.get("newPage")) if diff.get("newPage") else None
        ev = diff.setdefault("evidence", {})

        # 维度 1：独立检测质量（提取完整性 + 视觉/信号互证）
        q_extract = 1.0
        for page in (old_p, new_p):
            if not page:
                continue
            if page.get("garbledNativeText") and not page.get("textExtractable"):
                q_extract = min(q_extract, 0.55)
            elif page.get("ocrError"):
                q_extract = min(q_extract, 0.65)
            elif page.get("ocrBlocks"):
                scores = [float(u.get("score") or 0.8) for u in page.get("ocrBlocks") or []]
                avg_ocr = sum(scores) / len(scores) if scores else 0.82
                q_extract = min(q_extract, max(0.55, min(0.95, avg_ocr)))
        if ev.get("kind") == "undecodable_image_pair":
            q_extract = min(q_extract, 0.50)

        if "visualCorroboration" in ev:
            q_corrob = max(0.35, min(1.0, float(ev["visualCorroboration"])))
        elif diff.get("method") == "opencv-visual":
            q_corrob = 0.96
        elif diff.get("diffType") == "pdf_object":
            q_corrob = 0.98
        else:
            q_corrob = 0.90

        det_score = round(min(0.99, max(0.35, 0.55 * q_extract + 0.45 * q_corrob)), 2)
        det_bucket = "high" if det_score >= 0.85 else ("medium" if det_score >= 0.70 else "low")
        diff["confidence"] = det_score
        diff["detectionConfidence"] = {
            "score": det_score,
            "bucket": det_bucket,
            "calibrationStatus": "heuristic_uncalibrated",
            "extractionQuality": round(q_extract, 3),
            "visualCorroboration": round(q_corrob, 3),
        }

        # 维度 2：独立页面与区域对齐可信度
        op_no = diff.get("oldPage")
        np_no = diff.get("newPage")
        pinfo = pair_info_map.get((op_no, np_no))
        if pinfo is not None:
            raw_align = float(pinfo["score"])
            page_rel = str(pinfo["relation"])
            page_conf = bool(pinfo["confident"])
        elif op_no is None and np_no is None:
            raw_align = 1.0
            page_rel = "document_level"
            page_conf = True
        else:
            raw_align = 0.88
            page_rel = "unpaired_or_structural"
            page_conf = bool(op_no and np_no)

        q_align = max(0.35, min(1.0, raw_align))
        if ev.get("kind") in {"missing_table", "added_table", "missing_image", "added_image"}:
            q_align = min(q_align, 0.90)
        region_aligned = bool(page_conf or (op_no is None and np_no is None))
        diff["alignmentConfidence"] = {
            "pageMatchScore": round(q_align, 3),
            "pageRelation": page_rel,
            "pageConfident": page_conf,
            "regionAligned": region_aligned,
        }

        # 保留兼容键位并明确标注 heuristic_uncalibrated
        ev["confidenceFactors"] = {
            "extractionQuality": round(q_extract, 3),
            "alignmentQuality": round(q_align, 3),
            "visualCorroboration": round(q_corrob, 3),
            "calibrationBucket": det_bucket,
            "calibrationStatus": "heuristic_uncalibrated",
        }


def build_summary_reliability_scores(
    diffs: list[dict[str, Any]],
    old_pages: list[dict[str, Any]],
    new_pages: list[dict[str, Any]],
    pairs: list[dict[str, Any]],
    coverage: dict[str, Any],
    uninspected_regions: list[dict[str, Any]] | None = None,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    """产出文档级相互独立的 Detection Confidence、Alignment Confidence 与 Coverage Completeness。"""
    det_scores = [
        float((d.get("detectionConfidence") or {}).get("score") or d.get("confidence") or 0.0)
        for d in diffs
        if isinstance(d, dict)
    ]
    if det_scores:
        det_mean = round(sum(det_scores) / len(det_scores), 3)
        det_min = round(min(det_scores), 3)
    else:
        det_mean = 1.0
        det_min = 1.0
    detection_summary = {
        "meanScore": det_mean,
        "minScore": det_min,
        "calibrationStatus": "heuristic_uncalibrated",
        "diffCount": len(det_scores),
    }

    total_pairs = max(1, len(pairs))
    confident_pairs = sum(1 for p in pairs if p.get("confident"))
    uncertain_pairs = sum(1 for p in pairs if p.get("relation") in {"uncertain", "unreadable"})
    pair_scores = [float(p.get("score") or (1.0 if p.get("confident") else 0.0)) for p in pairs]
    alignment_summary = {
        "score": round(sum(pair_scores) / len(pair_scores), 4) if pair_scores else 1.0,
        "confidentPairRatio": round(confident_pairs / total_pairs, 4),
        "confidentPairs": confident_pairs,
        "uncertainPairs": uncertain_pairs,
        "totalPairs": len(pairs),
    }

    module_keys = ("text", "tables", "vectors", "images", "visual", "ocr", "qr", "objects", "integrity")
    weights = {"verified": 1.0, "not_needed": 1.0, "not_present": 1.0, "partial_gm": 0.85, "partial": 0.5, "failed": 0.0, "not_run": 0.0, "not_implemented": 0.0}
    by_module = {k: str(coverage.get(k) or "not_run") for k in module_keys}
    active_modules = [v for v in by_module.values() if v not in {"not_present", "not_needed"}]
    if active_modules:
        mod_ratio = sum(weights.get(v, 0.5) for v in active_modules) / float(len(active_modules))
    else:
        mod_ratio = 1.0

    all_pages = list(old_pages) + list(new_pages)
    uninspected = list(uninspected_regions or [])
    blocking_uninspected = sum(1 for r in uninspected if r.get("blocking"))
    page_penalty = min(0.5, 0.08 * blocking_uninspected) if all_pages else 0.0
    coverage_summary = {
        "overallRatio": round(max(0.0, mod_ratio - page_penalty), 4),
        "byModule": by_module,
        "uninspectedRegions": uninspected[:50],
        "blockingUninspectedCount": blocking_uninspected,
    }
    return detection_summary, alignment_summary, coverage_summary


def _numbers_grounded(explanation: str, old_text: str, new_text: str, diff: dict[str, Any]) -> bool:
    exp_nums = {tok.replace(",", "") for tok in _NUM_TOKEN.findall(explanation or "")}
    if not exp_nums:
        return True
    allowed = {
        tok.replace(",", "")
        for tok in _NUM_TOKEN.findall(f"{old_text} {new_text}")
    }
    for key in ("oldPage", "newPage"):
        if diff.get(key) is not None:
            allowed.add(str(int(diff[key])))
    return exp_nums.issubset(allowed)


def run_semantic_verification(
    diffs: list[dict[str, Any]],
    verifier: SemanticVerifier | None = None,
    *,
    max_calls: int = 6,
) -> None:
    """Optionally attach grounded semanticOverlay without mutating deterministic facts."""
    engine = verifier or ModelSceneSemanticVerifier()
    calls = 0
    for diff in diffs:
        if calls >= max_calls:
            break
        if diff.get("diffType") not in {"text", "business_content", "graphic"}:
            continue
        old_text = str(diff.get("oldText") or "")
        new_text = str(diff.get("newText") or "")
        if diff.get("diffType") in _PROTECTED_TYPES or tokens_differ(old_text, new_text):
            continue
        calls += 1
        try:
            verdict_data = engine.verify_diff(diff) or {}
        except Exception as exc:  # noqa: BLE001
            logger.warning("semantic overlay skipped for page diff: %s", exc)
            continue
        if not isinstance(verdict_data, dict) or not verdict_data:
            continue
        judgment = str(verdict_data.get("judgment") or "uncertain")
        if judgment not in {"substantive_diff", "equivalent_phrasing", "chart_value_diff", "uncertain"}:
            judgment = "uncertain"
        explanation = str(verdict_data.get("explanation") or "")[:500]
        grounded = _numbers_grounded(explanation, old_text, new_text, diff)
        diff["semanticOverlay"] = {
            "model": getattr(engine, "name", "semantic-verifier"),
            "judgment": judgment,
            "explanation": explanation,
            "groundedEvidenceVerified": grounded,
        }
        # Asymmetric guardrail: never suppress or clear critical/ungrounded diffs.
        if (
            judgment == "equivalent_phrasing"
            and grounded
            and diff.get("diffType") not in _PROTECTED_TYPES
            and not tokens_differ(old_text, new_text)
        ):
            ev = diff.setdefault("evidence", {})
            ev["suggestedEquivalent"] = True
