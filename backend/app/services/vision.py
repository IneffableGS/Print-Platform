import hashlib
import json
import logging
import re
from collections import OrderedDict
from typing import Any

from app.prompts import prompt_revision, render
from app.services.model_scene import (
    ModelSceneError,
    complete,
    configured,
    model_name,
    platform_label,
    status as model_scene_status,
)

logger = logging.getLogger(__name__)

MAX_BATCH_PAGES = 4
_AUDIT_VERDICTS = {"CONSISTENT", "MINOR_DIFF", "CRITICAL_DIFF"}
_CACHE: OrderedDict[str, dict[str, Any]] = OrderedDict()
_CACHE_LIMIT = 200


class VisionServiceError(Exception):
    def __init__(
        self,
        message: str,
        status_code: int = 500,
        is_quota_exhausted: bool = False,
        attempts: list[dict[str, Any]] | None = None,
    ):
        super().__init__(message)
        self.status_code = status_code
        self.is_quota_exhausted = is_quota_exhausted
        self.attempts = attempts or []


def _model_scene_provider() -> dict[str, Any] | None:
    if not configured():
        return None
    return {
        "id": "ai-model-platform",
        "name": "AI 基座平台",
        "vendor": "Private Model Scene",
        "model": platform_label(),
        "tier": 0,
        "envKey": "MODEL_CLIENT_KEY",
        "role": "PDF 对比验证 / Domain 场景调用（GLM-5.3-Flash）",
        "kind": "model_scene",
        # 与 configured() 对齐，避免只用裸环境变量导致 health 分叉
        "api_key": "configured",
        "json_mode": False,
    }


def _providers() -> list[dict[str, Any]]:
    """只保留 AI 基座。不调用公有云或其他外部大模型。"""
    scene = _model_scene_provider()
    return [scene] if scene else []


def vision_health() -> dict[str, Any]:
    providers = []
    for item in _providers():
        providers.append(
            {
                "id": item["id"],
                "name": item["name"],
                "vendor": item["vendor"],
                "model": item["model"],
                "tier": item["tier"],
                "envKey": item["envKey"],
                "configured": bool(item["api_key"]),
                "role": item["role"],
            }
        )
    configured_count = sum(1 for item in providers if item["configured"])
    scene = model_scene_status()
    scene_ready = bool(scene["configured"])
    if scene_ready:
        recognize_prefer = "model_scene"
        recognize_fallback = "none"
    else:
        recognize_prefer = "none"
        recognize_fallback = "none"
    return {
        "visionConfigured": configured_count > 0 or scene_ready,
        "configuredCount": configured_count,
        "providers": providers,
        "modelPlatformConfigured": scene_ready,
        "modelPlatformModel": scene["model"],
        "modelPlatformName": scene["name"],
        "recognizePrefer": recognize_prefer,
        "recognizeFallback": recognize_fallback,
        "maxBatchPages": MAX_BATCH_PAGES,
        "scenes": scene.get("scenes") or {},
        "sceneButtons": {
            "recognize": "页图识别",
            "audit": "文本裁定",
        },
        "orchestration": {
            "pageVerify": ["recognize", "audit"],
            "allPagesVerify": ["recognize", "audit"],
            "finalVerify": ["audit"],
        },
    }


def _parse_json(raw_text: str) -> Any:
    stripped = re.sub(r"^```json\s*", "", raw_text.strip(), flags=re.IGNORECASE)
    stripped = re.sub(r"^```\s*", "", stripped)
    stripped = re.sub(r"\s*```$", "", stripped).strip()
    try:
        return json.loads(stripped)
    except json.JSONDecodeError:
        start = stripped.find("{")
        end = stripped.rfind("}")
        if start >= 0 and end > start:
            return json.loads(stripped[start : end + 1])
        raise ValueError("模型未返回有效 JSON 结构") from None


def _unwrap_scene_fields(parsed: Any) -> Any:
    """Historical domains return refine/filter fields. A scene that already
    speaks the page schema is left unchanged."""
    if not isinstance(parsed, dict):
        return parsed
    if any(key in parsed for key in ("fullText", "verdict", "results", "sectionName", "keyValues")):
        return parsed
    refined = parsed.get("articleRefineContent")
    if isinstance(refined, list):
        refined = "\n".join(str(item) for item in refined)
    if isinstance(refined, str) and refined.strip():
        try:
            inner = _parse_json(refined)
        except ValueError:
            inner = None
        if isinstance(inner, dict):
            return inner
        title = parsed.get("refineTitle")
        return {
            "sectionName": title or "",
            "headings": [title] if isinstance(title, str) and title else [],
            "fullText": refined,
            "paragraphs": [refined],
        }
    if "articleFilterResult" in parsed:
        text = str(parsed.get("articleFilterResult") or "")
        return {"summary": text, "fullText": text}
    return parsed


def _require_model_scene() -> None:
    if configured():
        return
    raise VisionServiceError(
        "未配置 AI 基座。本系统只通过 AI 基座调用 GLM-5.3-Flash，不调用外部大模型。",
        503,
        False,
        [],
    )


def _cache_get(key: str) -> dict[str, Any] | None:
    value = _CACHE.get(key)
    if value is not None:
        _CACHE.move_to_end(key)
    return value


def _cache_set(key: str, value: dict[str, Any]) -> None:
    _CACHE[key] = value
    _CACHE.move_to_end(key)
    while len(_CACHE) > _CACHE_LIMIT:
        _CACHE.popitem(last=False)


def _cache_key(page_number: int, image_base64: str) -> tuple[str, str]:
    cleaned = re.sub(r"^data:image/\w+;base64,", "", image_base64)
    digest = hashlib.sha256(cleaned.encode("utf-8")).hexdigest()
    return cleaned, f"{page_number}:{digest}:{prompt_revision()}"


def _section_line(section_hint: str) -> str:
    hint = section_hint.strip()
    return f"参考章节分类：{hint}" if hint else "未提供章节分类。"


def _xml_for_model(xml_summary: dict | None) -> dict[str, str] | None:
    """Drop blank XML fields. The product does not do three-way XML comparison."""
    if not isinstance(xml_summary, dict):
        return None
    kept = {
        str(key): text
        for key, value in xml_summary.items()
        if (text := str(value or "").strip())
    }
    return kept or None


def _normalize_page(page_number: int, data: dict[str, Any], hint: str, provider: str, model: str, trace: list, note: str) -> dict[str, Any]:
    return {
        "pageNumber": page_number,
        "sectionName": data.get("sectionName") or hint or "合同页面",
        "pageCode": data.get("pageCode"),
        "headings": data.get("headings") if isinstance(data.get("headings"), list) else [],
        "keyValues": data.get("keyValues") if isinstance(data.get("keyValues"), list) else [],
        "tables": data.get("tables") if isinstance(data.get("tables"), list) else [],
        "visualElements": data.get("visualElements") if isinstance(data.get("visualElements"), list) else [],
        "paragraphs": data.get("paragraphs") if isinstance(data.get("paragraphs"), list) else [],
        "fullText": data.get("fullText") or "",
        "ocrNote": note,
        "providerUsed": provider,
        "modelUsed": model,
        "fallbackTrace": trace,
    }


def _recognize_via_model_scene(
    page_number: int,
    cleaned: str,
    mime: str,
    vector_text_hint: str,
    section_hint: str,
) -> dict[str, Any]:
    hint_block = (
        f"PDF矢量层已有参考文本（可能仅含侧边栏或部分字段，请以图像全貌补全全部主体内容）：\n{vector_text_hint[:1200]}"
        if vector_text_hint
        else "该页PDF矢量文本极少或为空（纯图片/扫描页），请完整识别画面内全部内容。"
    )
    rendered = render(
        "recognize",
        page_number=str(page_number),
        section_line=_section_line(section_hint),
        hint_block=hint_block,
    )
    raw = complete(
        "",
        [
            {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{cleaned}"}},
            {"type": "text", "text": rendered.body},
        ],
        task="recognize",
        title=rendered.title,
    )
    parsed = _unwrap_scene_fields(_parse_json(raw))
    data = parsed if isinstance(parsed, dict) else {}
    model = model_name()
    trace = [
        {
            "providerId": "ai-model-platform",
            "providerName": "AI 基座平台",
            "model": model,
            "status": "SUCCESS",
        }
    ]
    normalized = _normalize_page(
        page_number,
        data,
        section_hint,
        "AI 基座平台",
        model,
        trace,
        f"由 AI 基座平台 [{model}] 完成页图识别（未上传 PDF 文件）",
    )
    normalized["ocrEngineType"] = "model_scene"
    return normalized


def recognize_page(page_number: int, image_base64: str, mime_type: str | None = None, vector_text_hint: str = "", section_hint: str = "", engine: str | None = None) -> dict[str, Any]:
    """Recognize one rendered PDF page image through the AI base only.

    Never uploads PDF files and never calls a public-cloud model.
    """
    engine_name = (engine or "").strip().lower()
    cleaned, key = _cache_key(page_number, image_base64)
    cached = _cache_get(key)
    if cached:
        return cached
    mime = mime_type or "image/jpeg"

    if configured() and engine_name in {"", "model_scene", "ai-base", "ai_base"}:
        try:
            normalized = _recognize_via_model_scene(
                page_number, cleaned, mime, vector_text_hint, section_hint
            )
        except ModelSceneError as exc:
            status_code = 503 if exc.http_status in {401, 403} else 502
            raise VisionServiceError(str(exc), status_code, False, []) from exc
        except (ValueError, json.JSONDecodeError) as exc:
            raise VisionServiceError(f"AI 基座返回无法解析：{exc}", 502, False, []) from exc
        _cache_set(key, normalized)
        return normalized

    _require_model_scene()
    raise VisionServiceError("AI 基座未启用。", 503, False, [])


def recognize_batch(pages: list[dict[str, Any]]) -> dict[str, Any]:
    selected = [page for page in pages if page.get("pageNumber") and page.get("imageBase64")][:MAX_BATCH_PAGES]
    if not selected:
        raise VisionServiceError("pages 列表中无有效页面图像数据", 400, False, [])
    results: dict[int, dict[str, Any]] = {}
    uncached: list[dict[str, Any]] = []
    cached_count = 0
    for page in selected:
        cleaned, key = _cache_key(int(page["pageNumber"]), str(page["imageBase64"]))
        hit = _cache_get(key)
        if hit:
            results[int(page["pageNumber"])] = hit
            cached_count += 1
        else:
            uncached.append({**page, "base64Clean": cleaned, "cacheKey": key})
    provider_used = None
    model_used = None
    trace = None
    if len(uncached) == 1:
        single = recognize_page(
            int(uncached[0]["pageNumber"]),
            str(uncached[0]["imageBase64"]),
            uncached[0].get("mimeType"),
            str(uncached[0].get("vectorTextHint") or ""),
            str(uncached[0].get("sectionHint") or ""),
        )
        results[int(uncached[0]["pageNumber"])] = single
        provider_used = single.get("providerUsed")
        model_used = single.get("modelUsed")
        trace = single.get("fallbackTrace")
    elif len(uncached) > 1:
        for item in uncached:
            single = recognize_page(
                int(item["pageNumber"]),
                str(item["imageBase64"]),
                item.get("mimeType"),
                str(item.get("vectorTextHint") or ""),
                str(item.get("sectionHint") or ""),
            )
            results[int(item["pageNumber"])] = single
            provider_used = single.get("providerUsed")
            model_used = single.get("modelUsed")
            trace = single.get("fallbackTrace")
    ordered = [results[int(page["pageNumber"])] for page in selected if int(page["pageNumber"]) in results]
    return {
        "results": ordered,
        "cachedCount": cached_count,
        "providerUsed": provider_used,
        "modelUsed": model_used,
        "fallbackTrace": trace,
    }


def _normalize_audit(page_number: int, data: dict[str, Any], provider: str, model: str, trace: list[dict[str, Any]]) -> dict[str, Any]:
    verdict = data.get("verdict") if data.get("verdict") in _AUDIT_VERDICTS else "MINOR_DIFF"
    confidence = data.get("confidence") if data.get("confidence") in {"high", "medium", "low"} else None
    return {
        "pageNumber": data.get("pageNumber") or page_number,
        "verdict": verdict,
        "summary": data.get("summary") or "",
        "keyFindings": data.get("keyFindings") if isinstance(data.get("keyFindings"), list) else [],
        "fieldFindings": data.get("fieldFindings") if isinstance(data.get("fieldFindings"), list) else [],
        "templateFixSuggestion": data.get("templateFixSuggestion") or "",
        "confidence": confidence,
        "providerUsed": provider,
        "modelUsed": model,
        "fallbackTrace": trace,
    }


def audit_page(page_number: int, old_elements: dict | None, new_elements: dict | None, xml_summary: dict | None, engine: str | None = None) -> dict[str, Any]:
    def compact(elements: dict | None) -> dict | None:
        if not isinstance(elements, dict):
            return None
        key_values = elements.get("keyValues") if isinstance(elements.get("keyValues"), list) else []
        tables = elements.get("tables") if isinstance(elements.get("tables"), list) else []
        visuals = elements.get("visualElements") if isinstance(elements.get("visualElements"), list) else []
        return {
            "sectionName": elements.get("sectionName"),
            "pageCode": elements.get("pageCode"),
            "keyValues": key_values[:40],
            "tablesCount": len(tables),
            "visualElements": visuals,
            "excerpt": str(elements.get("fullText") or "")[:1500],
        }

    payload: dict[str, Any] = {
        "pageNumber": page_number,
        "oldPage": compact(old_elements),
        "newPage": compact(new_elements),
    }
    xml_kept = _xml_for_model(xml_summary)
    if xml_kept:
        payload["xmlSummary"] = xml_kept
    rendered = render(
        "page_audit",
        page_number=str(page_number),
        payload=json.dumps(payload, ensure_ascii=False),
    )

    _require_model_scene()
    try:
        raw = complete(
            "",
            [{"type": "text", "text": rendered.body}],
            task="audit",
            title=rendered.title,
        )
        parsed = _unwrap_scene_fields(_parse_json(raw))
    except ModelSceneError as exc:
        status_code = 503 if exc.http_status in {401, 403} else 502
        raise VisionServiceError(str(exc), status_code, False, []) from exc
    except (ValueError, json.JSONDecodeError) as exc:
        raise VisionServiceError(f"AI 基座返回无法解析：{exc}", 502, False, []) from exc
    data = parsed if isinstance(parsed, dict) else {}
    if data.get("verdict") not in _AUDIT_VERDICTS:
        raise VisionServiceError("AI 基座未返回有效核对结论", 502, False, [])
    model = model_name()
    return _normalize_audit(
        page_number,
        data,
        "AI 基座平台",
        model,
        [
            {
                "providerId": "ai-model-platform",
                "providerName": "AI 基座平台",
                "model": model,
                "status": "SUCCESS",
                "sceneTask": "audit",
            }
        ],
    )


def one_click_verify_page(
    page_number: int,
    old_image_base64: str | None,
    new_image_base64: str | None,
    mime_type: str | None = None,
    old_elements: dict | None = None,
    new_elements: dict | None = None,
    xml_summary: dict | None = None,
    section_hint: str = "",
    engine: str | None = None,
) -> dict[str, Any]:
    """兼容入口：单页识别 + 语义核对，只串联 recognize / audit 两个场景。"""
    engine_name = (engine or "").strip().lower()
    mime = mime_type or "image/jpeg"
    use_scene = configured() and engine_name in {
        "",
        "model_scene",
        "ai-base",
        "ai_base",
        "one_click",
    }
    if not use_scene:
        _require_model_scene()
        raise VisionServiceError("AI 基座未启用。", 503, False, [])

    old_result = None
    new_result = None
    try:
        if old_image_base64:
            old_result = recognize_page(
                page_number,
                old_image_base64,
                mime,
                str((old_elements or {}).get("fullText") or ""),
                section_hint,
                "model_scene",
            )
        if new_image_base64:
            new_result = recognize_page(
                page_number,
                new_image_base64,
                mime,
                str((new_elements or {}).get("fullText") or ""),
                section_hint,
                "model_scene",
            )
        audit = audit_page(
            page_number,
            old_result or old_elements,
            new_result or new_elements,
            xml_summary,
            "model_scene",
        )
    except ModelSceneError as exc:
        status_code = 503 if exc.http_status in {401, 403} else 502
        raise VisionServiceError(str(exc), status_code, False, []) from exc

    return {
        "pageNumber": page_number,
        "oldResult": old_result,
        "newResult": new_result,
        "aiAudit": audit,
        "providerUsed": "AI 基座平台",
        "modelUsed": model_name(),
        "sceneTask": "recognize+audit",
        "oneClickFallback": True,
    }