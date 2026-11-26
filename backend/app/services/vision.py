import hashlib
import json
import logging
import re
from collections import OrderedDict
from typing import Any

from app.services.model_scene import (
    ModelSceneError,
    SceneTask,
    complete,
    configured,
    model_name,
    platform_label,
    status as model_scene_status,
)

logger = logging.getLogger(__name__)

MAX_BATCH_PAGES = 4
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
            "recognize": "本页 AI 识别",
            "audit": "本页 AI 语义核对",
            "one_click": "一键核对",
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
    return cleaned, f"{page_number}:{digest}"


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
    prompt = "\n".join(
        [
            f"你是一位资深保险合同单证质检与文档结构化识别专家。请完整识别第 {page_number} 页电子保单合同图片中的全部可见文字、表格、键值对以及视觉元素。",
            f"参考章节分类：{section_hint}" if section_hint else "",
            hint_block,
            "请严格输出一个纯 JSON 对象，包含 pageNumber、sectionName、pageCode、headings、keyValues、tables、visualElements、paragraphs、fullText。",
        ]
    )
    raw = complete(
        "你是中国保险电子保单全要素视觉识别引擎。严格输出忠实于图像内容的 JSON，严禁编造保单号、身份证号或金额。不要输出 Markdown。",
        [
            {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{cleaned}"}},
            {"type": "text", "text": prompt},
        ],
        task="recognize",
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
    verdict = data.get("verdict") if data.get("verdict") in {"CONSISTENT", "MINOR_DIFF", "CRITICAL_DIFF"} else "MINOR_DIFF"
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

    payload = {
        "pageNumber": page_number,
        "xmlSummary": xml_summary or {},
        "oldPage": compact(old_elements),
        "newPage": compact(new_elements),
    }
    prompt = (
        f"请对第 {page_number} 页电子保单的打印服务商与打印平台元素识别结果与 XML 承保数据进行单页语义核对。\n"
        "定责：CRITICAL_DIFF=保单合同号/投保人/被保人/保额/保费/险种等关键冲突；"
        "MINOR_DIFF=措辞或非关键差异；CONSISTENT=关键字段语义一致。\n"
        "严格输出 JSON："
        '{"pageNumber": %s, "verdict": "CONSISTENT | MINOR_DIFF | CRITICAL_DIFF",'
        ' "summary": "", "keyFindings": [], "fieldFindings": [], "templateFixSuggestion": "", "confidence": "high|medium|low"}'
        f"\n输入数据：\n{json.dumps(payload, ensure_ascii=False)}"
    ) % page_number
    system_instruction = (
        "你是保险打印平台质量审查专家。只根据输入的 oldPage/newPage/xmlSummary 判断，"
        "不得编造数值。只输出 JSON，不要 Markdown。"
    )
    user_parts = [{"type": "text", "text": prompt}]

    _require_model_scene()
    try:
        raw = complete(system_instruction, user_parts, task="audit")
    except ModelSceneError as exc:
        status_code = 503 if exc.http_status in {401, 403} else 502
        raise VisionServiceError(str(exc), status_code, False, []) from exc
    parsed = _unwrap_scene_fields(_parse_json(raw))
    data = parsed if isinstance(parsed, dict) else {}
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
    """一键核对场景：同一页完成识别（可含双图）+ 语义核对。

    Prefer MODEL_DOMAIN_ONE_CLICK. If the platform returns only recognition or
    only audit fields, fall back to chaining recognize + audit scenes.
    """
    engine_name = (engine or "").strip().lower()
    mime = mime_type or "image/jpeg"
    model = model_name()
    trace_base = {
        "providerId": "ai-model-platform",
        "providerName": "AI 基座平台",
        "model": model,
        "status": "SUCCESS",
        "sceneTask": "one_click",
    }

    def compact(elements: dict | None) -> dict | None:
        if not isinstance(elements, dict):
            return None
        key_values = elements.get("keyValues") if isinstance(elements.get("keyValues"), list) else []
        return {
            "sectionName": elements.get("sectionName"),
            "pageCode": elements.get("pageCode"),
            "keyValues": key_values[:40],
            "excerpt": str(elements.get("fullText") or "")[:1200],
        }

    use_scene = configured() and engine_name in {"", "model_scene", "ai-base", "ai_base", "one_click"}
    if use_scene:
        user_parts: list[dict[str, Any]] = []
        if old_image_base64:
            cleaned_old, _ = _cache_key(page_number, old_image_base64)
            user_parts.append(
                {
                    "type": "image_url",
                    "image_url": {"url": f"data:{mime};base64,{cleaned_old}"},
                }
            )
        if new_image_base64:
            cleaned_new, _ = _cache_key(page_number + 10_000, new_image_base64)
            user_parts.append(
                {
                    "type": "image_url",
                    "image_url": {"url": f"data:{mime};base64,{cleaned_new}"},
                }
            )
        payload = {
            "pageNumber": page_number,
            "sectionHint": section_hint,
            "xmlSummary": xml_summary or {},
            "oldPageHint": compact(old_elements),
            "newPageHint": compact(new_elements),
        }
        prompt = (
            f"这是「一键核对」任务：对第 {page_number} 页先做结构化识别，再做打印服务商与打印平台语义核对。"
            f"{'参考章节：' + section_hint if section_hint else ''}\n"
            "若有两张图：第一张=打印服务商 PDF 页，第二张=打印平台 PDF 页。\n"
            "严格输出一个 JSON：\n"
            "{\n"
            '  "oldRecognition": {pageNumber, sectionName, pageCode, headings, keyValues, tables, visualElements, paragraphs, fullText},\n'
            '  "newRecognition": {pageNumber, sectionName, pageCode, headings, keyValues, tables, visualElements, paragraphs, fullText},\n'
            '  "audit": {pageNumber, verdict: CONSISTENT|MINOR_DIFF|CRITICAL_DIFF, summary, keyFindings, fieldFindings, templateFixSuggestion, confidence}\n'
            "}\n"
            f"上下文：\n{json.dumps(payload, ensure_ascii=False)}"
        )
        scene_error: Exception | None = None
        data: dict[str, Any] = {}
        try:
            raw = complete(
                "你是保险电子保单一键核对引擎。先忠实识别页图，再给出语义核对结论。"
                "严禁编造保单合同号/金额。只输出 JSON。",
                [*user_parts, {"type": "text", "text": prompt}],
                task="one_click",
            )
            parsed = _unwrap_scene_fields(_parse_json(raw))
            data = parsed if isinstance(parsed, dict) else {}
        except ModelSceneError as exc:
            scene_error = exc
            logger.warning("one_click scene call failed, will chain recognize+audit: %s", exc)
        except (ValueError, json.JSONDecodeError) as exc:
            scene_error = exc
            logger.warning("one_click scene parse failed, will chain recognize+audit: %s", exc)

        old_rec = data.get("oldRecognition") if isinstance(data.get("oldRecognition"), dict) else None
        new_rec = data.get("newRecognition") if isinstance(data.get("newRecognition"), dict) else None
        audit_raw = data.get("audit") if isinstance(data.get("audit"), dict) else None

        # Flat response fallback: treat whole object as recognition for the side that has an image.
        if not old_rec and not new_rec and any(
            key in data for key in ("fullText", "keyValues", "sectionName")
        ):
            if old_image_base64 and not new_image_base64:
                old_rec = data
            elif new_image_base64 and not old_image_base64:
                new_rec = data
            elif old_image_base64:
                old_rec = data

        if not audit_raw and data.get("verdict") in {
            "CONSISTENT",
            "MINOR_DIFF",
            "CRITICAL_DIFF",
        }:
            audit_raw = data

        old_result = None
        new_result = None
        if old_rec:
            old_result = _normalize_page(
                page_number,
                old_rec,
                section_hint,
                "AI 基座平台",
                model,
                [{**trace_base, "side": "old"}],
                f"一键核对·打印服务商页识别 [{model}]",
            )
            old_result["ocrEngineType"] = "model_scene"
        if new_rec:
            new_result = _normalize_page(
                page_number,
                new_rec,
                section_hint,
                "AI 基座平台",
                model,
                [{**trace_base, "side": "new"}],
                f"一键核对·打印平台页识别 [{model}]",
            )
            new_result["ocrEngineType"] = "model_scene"

        audit = (
            _normalize_audit(
                page_number,
                audit_raw,
                "AI 基座平台",
                model,
                [trace_base],
            )
            if audit_raw
            else None
        )

        # Chain fallback when one_click scene only partially answered.
        need_chain = (
            (old_image_base64 and not old_result)
            or (new_image_base64 and not new_result)
            or not audit
        )
        if need_chain:
            try:
                if old_image_base64 and not old_result:
                    old_result = recognize_page(
                        page_number,
                        old_image_base64,
                        mime,
                        str((old_elements or {}).get("fullText") or ""),
                        section_hint,
                        "model_scene",
                    )
                if new_image_base64 and not new_result:
                    new_result = recognize_page(
                        page_number,
                        new_image_base64,
                        mime,
                        str((new_elements or {}).get("fullText") or ""),
                        section_hint,
                        "model_scene",
                    )
                if not audit:
                    audit = audit_page(
                        page_number,
                        old_result or old_elements,
                        new_result or new_elements,
                        xml_summary,
                        "model_scene",
                    )
            except (ModelSceneError, VisionServiceError) as chain_exc:
                if scene_error is not None:
                    raise VisionServiceError(
                        f"一键核对失败（场景：{scene_error}；串联：{chain_exc}）",
                        502,
                        False,
                        [],
                    ) from chain_exc
                raise

        return {
            "pageNumber": page_number,
            "oldResult": old_result,
            "newResult": new_result,
            "aiAudit": audit,
            "providerUsed": "AI 基座平台",
            "modelUsed": model,
            "sceneTask": "one_click",
            "oneClickFallback": bool(scene_error) or need_chain,
        }

    _require_model_scene()
    raise VisionServiceError("AI 基座未启用。", 503, False, [])
