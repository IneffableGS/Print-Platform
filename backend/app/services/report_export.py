from __future__ import annotations

import base64
import csv
import html
import io
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.core.config import Settings
from app.services.evidence_crop import resolve_evidence_file

_VERDICT_TEXT = {
    "PASS": "校验通过",
    "FAIL": "核验不通过（存在差异）",
    "PENDING_RETEST": "待复测",
}
_ENGINE_TEXT = {
    "ai_final": "AI 终验",
    "rule_fallback": "规则降级终验",
    "local_ocr_preview": "仅本地 OCR 预览（不作为双版本一致结论）",
}


def _escape(value: object) -> str:
    return html.escape("" if value is None else str(value))


def _load_evidence_bytes(settings: Settings, rel_path: str | None) -> tuple[str, bytes] | None:
    raw = (rel_path or "").strip().lstrip("/")
    if not raw or "/" not in raw:
        return None
    record_id, filename = raw.split("/", 1)
    file_path = resolve_evidence_file(settings, record_id, filename)
    if file_path is None:
        return None
    try:
        return (filename, file_path.read_bytes())
    except OSError:
        return None


def _render_evidence_img(
    settings: Settings,
    rel_path: str | None,
    *,
    alt: str,
    embed_base64: bool,
    zip_files: dict[str, bytes] | None = None,
) -> str:
    loaded = _load_evidence_bytes(settings, rel_path)
    if loaded is None:
        return '<span class="muted">无局部截图</span>'
    filename, data = loaded
    if embed_base64:
        mime = "image/png" if filename.lower().endswith(".png") else "image/webp"
        b64 = base64.b64encode(data).decode("ascii")
        src = f"data:{mime};base64,{b64}"
    else:
        arc = f"evidence/{rel_path}"
        if zip_files is not None:
            zip_files[arc] = data
        src = arc
    return (
        f'<figure class="crop">'
        f'<figcaption>{_escape(alt)}</figcaption>'
        f'<img src="{_escape(src)}" alt="{_escape(alt)}" />'
        f"</figure>"
    )


def _render_html_report(
    settings: Settings,
    records: list[dict[str, Any]],
    *,
    embed_base64: bool,
    zip_files: dict[str, bytes] | None = None,
) -> str:
    now_str = datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M:%S")
    sections: list[str] = []
    for rec in records:
        rid = str(rec.get("id") or "")
        verdict = str(rec.get("verdict") or "")
        verdict_cls = "pass" if verdict == "PASS" else "fail" if verdict == "FAIL" else "warn"
        stats = rec.get("stats") or {}

        check_rows: list[str] = []
        for chk in rec.get("checksSnapshot") or []:
            if not isinstance(chk, dict):
                continue
            exempt = bool(chk.get("exempted"))
            status = "已豁免" if exempt else str(chk.get("status") or "")
            imgs = ""
            if chk.get("evidenceOldPath") or chk.get("evidenceNewPath"):
                imgs = (
                    '<div class="pair">'
                    + _render_evidence_img(
                        settings,
                        chk.get("evidenceOldPath"),
                        alt="旧版局部",
                        embed_base64=embed_base64,
                        zip_files=zip_files,
                    )
                    + _render_evidence_img(
                        settings,
                        chk.get("evidenceNewPath"),
                        alt="新版局部",
                        embed_base64=embed_base64,
                        zip_files=zip_files,
                    )
                    + "</div>"
                )
            check_rows.append(
                "<tr>"
                f"<td><strong>{_escape(chk.get('fieldLabel'))}</strong><div class='sub'>{_escape(chk.get('fieldKey'))}</div></td>"
                f"<td>{_escape(chk.get('oldPdfValue') or '-')}</td>"
                f"<td>{_escape(chk.get('newPdfValue') or '-')}</td>"
                f"<td><span class='badge {'exempt' if exempt else ''}'>{_escape(status)}</span>"
                f"{('<div class=sub>' + _escape(chk.get('exemptReason')) + '</div>') if exempt and chk.get('exemptReason') else ''}</td>"
                f"<td>{imgs or '<span class=muted>—</span>'}</td>"
                "</tr>"
            )

        diff_cards: list[str] = []
        for d in rec.get("compareDiffsSnapshot") or []:
            if not isinstance(d, dict):
                continue
            if not d.get("evidenceOldPath") and not d.get("evidenceNewPath") and not bool(d.get("exempted")):
                continue
            exempt = bool(d.get("exempted"))
            tag = "已豁免" if exempt else f"风险:{d.get('risk') or 'low'}"
            diff_cards.append(
                "<div class='diff-box'>"
                f"<div class='diff-head'><span>{_escape(d.get('fieldLabel') or d.get('diffType'))}</span>"
                f"<span class='badge {'exempt' if exempt else ''}'>{_escape(tag)}</span></div>"
                f"<div class='diff-text'>旧：{_escape(d.get('oldText') or '—')} ｜ 新：{_escape(d.get('newText') or '—')}</div>"
                "<div class='pair'>"
                + _render_evidence_img(
                    settings,
                    d.get("evidenceOldPath"),
                    alt=f"旧 P.{d.get('oldPage') or '-'}",
                    embed_base64=embed_base64,
                    zip_files=zip_files,
                )
                + _render_evidence_img(
                    settings,
                    d.get("evidenceNewPath"),
                    alt=f"新 P.{d.get('newPage') or '-'}",
                    embed_base64=embed_base64,
                    zip_files=zip_files,
                )
                + "</div></div>"
            )

        sections.append(
            f"<section class='card'>"
            f"<div class='card-head'>"
            f"<div><h2>{_escape(rec.get('policyNo'))} · 第 {_escape(rec.get('roundNo') or 1)} 轮</h2>"
            f"<div class='sub'>{_escape(rid)} · 审核人：{_escape(rec.get('reviewer'))} · 终验：{_escape(_ENGINE_TEXT.get(str(rec.get('verifyEngine')), str(rec.get('verifyEngine'))))}</div></div>"
            f"<span class='badge {verdict_cls}'>{_escape(_VERDICT_TEXT.get(verdict, verdict))}</span>"
            f"</div>"
            f"<div class='kpis'>"
            f"<span>一致：{stats.get('matchedCount', 0)}</span>"
            f"<span>有效差异：{stats.get('diffCount', 0)}</span>"
            f"<span>致命：{stats.get('blockerCount', 0)}</span>"
            f"<span>白名单豁免：{stats.get('exemptedCount', 0)}</span>"
            f"</div>"
            f"<table><thead><tr><th>核心字段</th><th>打印服务商 PDF</th><th>打印平台 PDF</th><th>结论</th><th>局部现场截图</th></tr></thead>"
            f"<tbody>{''.join(check_rows)}</tbody></table>"
            + (
                f"<h3>引擎缺陷现场截图 ({len(diff_cards)})</h3><div class='diff-grid'>{''.join(diff_cards)}</div>"
                if diff_cards
                else ""
            )
            + "</section>"
        )

    return (
        "<!doctype html><html lang='zh-CN'><head><meta charset='utf-8'/>"
        "<title>电子保单双版比对验收报告</title>"
        "<style>"
        "body{font-family:'Microsoft YaHei',system-ui,sans-serif;background:#f1f6fe;color:#0b1220;margin:0;padding:24px;line-height:1.55}"
        ".wrap{max-width:1160px;margin:0 auto}"
        "header{background:#fff;border:1px solid #d5e0ef;border-radius:14px;padding:18px 22px;margin-bottom:18px}"
        "h1{margin:0 0 6px;font-size:20px;color:#0b1220}"
        "h2{margin:0;font-size:17px}"
        "h3{margin:16px 0 10px;font-size:14px;color:#1e3a8a}"
        ".sub,.muted{font-size:12px;color:#475569}"
        ".card{background:#fff;border:1px solid #d5e0ef;border-radius:14px;padding:18px 20px;margin-bottom:16px}"
        ".card-head{display:flex;justify-content:space-between;align-items:flex-start;gap:12px;border-bottom:1px solid #e2e9f3;padding-bottom:10px;margin-bottom:12px}"
        ".kpis{display:flex;flex-wrap:wrap;gap:14px;font-size:13px;background:#fbfdff;border:1px solid #e2e9f3;border-radius:8px;padding:8px 12px;margin-bottom:12px}"
        ".badge{display:inline-block;padding:2px 8px;border-radius:999px;font-size:12px;font-weight:600;background:#eff6ff;color:#1e40af;border:1px solid #bfdbfe}"
        ".badge.pass{background:#eef8f2;color:#0a7d32;border-color:#c5e4d0}"
        ".badge.fail{background:#fdf2f2;color:#c42323;border-color:#f0c8c8}"
        ".badge.warn{background:#fbf6ee;color:#9a3412;border-color:#ead4b4}"
        ".badge.exempt{background:#f1f5fb;color:#475569;border-color:#d5e0ef}"
        "table{width:100%;border-collapse:collapse;font-size:13px}"
        "th,td{border-bottom:1px solid #e2e9f3;padding:8px 10px;text-align:left;vertical-align:top}"
        "th{background:#f1f5fb;font-weight:600}"
        ".pair{display:grid;grid-template-columns:repeat(2,minmax(120px,1fr));gap:8px;margin-top:6px}"
        ".crop{margin:0;border:1px solid #d5e0ef;border-radius:6px;padding:4px;background:#fbfdff}"
        ".crop figcaption{font-size:11px;color:#475569;margin-bottom:4px}"
        ".crop img{max-width:100%;height:auto;display:block;border-radius:4px}"
        ".diff-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(340px,1fr));gap:10px}"
        ".diff-box{border:1px solid #e2e9f3;border-radius:10px;padding:10px;background:#fbfdff}"
        ".diff-head{display:flex;justify-content:space-between;gap:8px;font-size:13px;font-weight:600;margin-bottom:4px}"
        ".diff-text{font-size:12px;color:#334155;word-break:break-all}"
        "</style></head><body><div class='wrap'>"
        f"<header><h1>保险电子保单双版比对 · 证据固化导出报告</h1>"
        f"<div class='sub'>导出时间：{_escape(now_str)} ｜ 合同记录数：{len(records)} 份</div></header>"
        f"{''.join(sections)}</div></body></html>"
    )


def build_export_markdown(records: list[dict[str, Any]]) -> bytes:
    blocks: list[str] = []
    for rec in records:
        verdict = str(rec.get("verdict") or "")
        engine = _ENGINE_TEXT.get(str(rec.get("verifyEngine")), str(rec.get("verifyEngine") or ""))
        lines = [
            f"# 电子保单对比验证归档记录 ({rec.get('id')})",
            "",
            f"- **保单合同号**: {rec.get('policyNo')} | **复测轮次**: 第 {rec.get('roundNo') or 1} 轮",
            f"- **验证时间**: {rec.get('createdAt')} | **终验引擎**: {engine}",
            f"- **最终结论**: {_VERDICT_TEXT.get(verdict, verdict)} | **审核人**: {rec.get('reviewer')}",
            f"- **审核备注**: {rec.get('notes') or '无'}",
            "",
            "| 字段名 | 旧PDF值 | 新PDF值 | 比对结论 | 截图索引 |",
            "| --- | --- | --- | --- | --- |",
        ]
        for chk in rec.get("checksSnapshot") or []:
            if not isinstance(chk, dict):
                continue
            status = "已豁免" if chk.get("exempted") else chk.get("status")
            crops = ", ".join(x for x in (chk.get("evidenceOldPath"), chk.get("evidenceNewPath")) if x) or "-"
            lines.append(
                f"| {chk.get('fieldLabel')} | {chk.get('oldPdfValue') or '-'} | {chk.get('newPdfValue') or '-'} | {status} | {crops} |"
            )
        blocks.append("\n".join(lines))
    return "\n\n---\n\n".join(blocks).encode("utf-8")


def build_export_html(settings: Settings, records: list[dict[str, Any]]) -> bytes:
    return _render_html_report(settings, records, embed_base64=True).encode("utf-8")


def build_export_zip(settings: Settings, records: list[dict[str, Any]]) -> bytes:
    zip_files: dict[str, bytes] = {}
    html_text = _render_html_report(settings, records, embed_base64=False, zip_files=zip_files)

    csv_buf = io.StringIO()
    writer = csv.writer(csv_buf)
    writer.writerow(
        [
            "记录编号",
            "保单合同号",
            "复测轮次",
            "上轮记录编号",
            "验收结论",
            "终验引擎",
            "数据来源",
            "审核人",
            "归档时间",
            "核对项数",
            "一致项",
            "有效差异项",
            "致命差异",
            "白名单豁免项",
            "局部截图数量",
            "审核备注",
        ]
    )
    for rec in records:
        stats = rec.get("stats") or {}
        crop_paths = set()
        for entry in [*(rec.get("checksSnapshot") or []), *(rec.get("compareDiffsSnapshot") or [])]:
            if isinstance(entry, dict):
                for key in ("evidenceOldPath", "evidenceNewPath"):
                    val = entry.get(key)
                    if isinstance(val, str) and val:
                        crop_paths.add(val)
        writer.writerow(
            [
                rec.get("id") or "",
                rec.get("policyNo") or "",
                rec.get("roundNo") or 1,
                rec.get("previousRecordId") or "",
                _VERDICT_TEXT.get(str(rec.get("verdict")), str(rec.get("verdict") or "")),
                _ENGINE_TEXT.get(str(rec.get("verifyEngine")), str(rec.get("verifyEngine") or "")),
                rec.get("source") or "MANUAL",
                rec.get("reviewer") or "",
                rec.get("createdAt") or "",
                stats.get("totalChecks", 0),
                stats.get("matchedCount", 0),
                stats.get("diffCount", 0),
                stats.get("blockerCount", 0),
                stats.get("exemptedCount", 0),
                len(crop_paths),
                (rec.get("notes") or "").replace("\n", " "),
            ]
        )
    csv_bytes = ("\ufeff" + csv_buf.getvalue()).encode("utf-8")

    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("index.html", html_text.encode("utf-8"))
        zf.writestr("verification_records.csv", csv_bytes)
        for arcname, content in sorted(zip_files.items()):
            zf.writestr(arcname, content)
    return out.getvalue()
