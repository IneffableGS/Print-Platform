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
        try:
            raw = model_scene.complete(
                "你是保险单证差异复核助手。仅根据 oldText 与 newText 判断是否为实质业务差异还是等价措辞。"
                '只输出 JSON：{"judgment":"substantive_diff|equivalent_phrasing|chart_value_diff|uncertain","explanation":""}',
                [{"type": "text", "text": json.dumps(payload, ensure_ascii=False)}],
                task="audit",
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("semantic verify call failed: %s", exc)
            return {}
        try:
            stripped = re.sub(r"^```json\s*|\s*```$", "", raw.strip(), flags=re.IGNORECASE)
            parsed = json.loads(stripped)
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
    """Replace static hardcoded confidence constants with 3-factor calibrated scores."""
    old_map = {int(p["pageNumber"]): p for p in old_pages}
    new_map = {int(p["pageNumber"]): p for p in new_pages}
    pair_score_map: dict[tuple[int | None, int | None], float] = {}
    for pair in pairs:
        op = pair.get("oldPage")
        np_no = pair.get("newPage")
        raw_score = pair.get("score")
        if raw_score is not None:
            pair_score_map[(op, np_no)] = float(raw_score)
        elif pair.get("relation") == "one_to_one" and pair.get("confident"):
            pair_score_map[(op, np_no)] = 0.92
        else:
            pair_score_map[(op, np_no)] = 0.72

    for diff in diffs:
        old_p = old_map.get(diff.get("oldPage")) if diff.get("oldPage") else None
        new_p = new_map.get(diff.get("newPage")) if diff.get("newPage") else None
        ev = diff.setdefault("evidence", {})

        # Factor 1: Extraction quality
        q_extract = 1.0
        for page in (old_p, new_p):
            if not page:
                continue
            if page.get("garbledNativeText") and not page.get("ocrBlocks"):
                q_extract = min(q_extract, 0.55)
            elif page.get("ocrError"):
                q_extract = min(q_extract, 0.65)
            elif page.get("ocrBlocks"):
                scores = [float(u.get("score") or 0.8) for u in page.get("ocrBlocks") or []]
                avg_ocr = sum(scores) / len(scores) if scores else 0.82
                q_extract = min(q_extract, max(0.55, min(0.95, avg_ocr)))

        # Factor 2: Alignment quality
        op_no = diff.get("oldPage")
        np_no = diff.get("newPage")
        raw_align = pair_score_map.get((op_no, np_no), 0.88)
        q_align = max(0.55, min(1.0, raw_align))
        if ev.get("kind") in {"missing_table", "added_table", "missing_image", "added_image"}:
            q_align = min(q_align, 0.90)

        # Factor 3: Visual corroboration
        if "visualCorroboration" in ev:
            q_corrob = max(0.35, min(1.0, float(ev["visualCorroboration"])))
        elif diff.get("method") == "opencv-visual":
            q_corrob = 0.96
        else:
            q_corrob = 0.90

        score = round(min(0.99, max(0.35, 0.45 * q_extract + 0.30 * q_align + 0.25 * q_corrob)), 2)
        bucket = "high" if score >= 0.85 else ("medium" if score >= 0.70 else "low")
        diff["confidence"] = score
        ev["confidenceFactors"] = {
            "extractionQuality": round(q_extract, 3),
            "alignmentQuality": round(q_align, 3),
            "visualCorroboration": round(q_corrob, 3),
            "calibrationBucket": bucket,
        }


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
