"""P0-3 不可变原始证据账本与跨引擎关系拓扑。"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from types import MappingProxyType
from typing import Any, Mapping


class EvidenceRelation(str, Enum):
    """多源证据间显式有向关系，杜绝静默删除与无据覆盖。"""

    DUPLICATE_OF = "DUPLICATE_OF"
    CORROBORATES = "CORROBORATES"
    EXPLAINS = "EXPLAINS"
    CONFLICTS_WITH = "CONFLICTS_WITH"
    UNRESOLVED = "UNRESOLVED"


_SKIP_PAYLOAD_KEYS = {"thumb", "pixels", "samples", "image", "mask", "memberBoxes"}


def _sanitize_value(value: Any, *, depth: int = 0) -> Any:
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, (bytes, bytearray, memoryview)):
        return f"<bytes:{len(value)}>"
    # 严禁在证据账本中驻留图像数组或高维像素矩阵
    if hasattr(value, "shape") and hasattr(value, "dtype"):
        return f"<ndarray:{getattr(value, 'shape', '?')}>"
    if isinstance(value, str):
        return value[:400]
    if depth >= 3:
        return str(value)[:200]
    if isinstance(value, Mapping):
        out: dict[str, Any] = {}
        for k, v in list(value.items())[:24]:
            ks = str(k)
            if ks in _SKIP_PAYLOAD_KEYS:
                continue
            out[ks] = _sanitize_value(v, depth=depth + 1)
        return out
    if isinstance(value, (list, tuple, set)):
        return [_sanitize_value(v, depth=depth + 1) for v in list(value)[:20]]
    return str(value)[:200]


def _copy_bbox(bbox: Any) -> dict[str, float] | None:
    if not isinstance(bbox, Mapping):
        return None
    try:
        return {
            "x0": round(float(bbox["x0"]), 2),
            "y0": round(float(bbox["y0"]), 2),
            "x1": round(float(bbox["x1"]), 2),
            "y1": round(float(bbox["y1"]), 2),
        }
    except (KeyError, TypeError, ValueError):
        return None


def _infer_source(diff: Mapping[str, Any], source_hint: str | None = None) -> str:
    if source_hint:
        return source_hint
    method = str(diff.get("method") or "").lower()
    dtype = str(diff.get("diffType") or "").lower()
    if "visual" in method:
        return "visual"
    if "object" in method or dtype == "pdf_object":
        return "objects"
    if "table" in method or dtype == "table_data":
        return "table"
    if "drawing" in method or "image" in method:
        return "graphics"
    if "zxing" in method or dtype == "qr":
        return "qr"
    if "page-match" in method or dtype == "page_structure":
        return "page_match"
    return "text"


@dataclass(frozen=True)
class DifferenceEvidence:
    """P0-3 不可变原始检测证据：融合层只读引用与建立关系边，禁止改写或销毁。"""

    evidence_id: str
    source: str
    method: str
    diff_type: str
    kind: str
    risk: str
    old_page: int | None
    new_page: int | None
    old_bbox_pdf: Mapping[str, float] | None
    new_bbox_pdf: Mapping[str, float] | None
    old_snippet: str
    new_snippet: str
    payload: Mapping[str, Any] = field(default_factory=lambda: MappingProxyType({}))

    def to_dict(self) -> dict[str, Any]:
        return {
            "evidenceId": self.evidence_id,
            "source": self.source,
            "method": self.method,
            "diffType": self.diff_type,
            "kind": self.kind,
            "risk": self.risk,
            "oldPage": self.old_page,
            "newPage": self.new_page,
            "oldBBoxPdf": dict(self.old_bbox_pdf) if self.old_bbox_pdf else None,
            "newBBoxPdf": dict(self.new_bbox_pdf) if self.new_bbox_pdf else None,
            "oldSnippet": self.old_snippet,
            "newSnippet": self.new_snippet,
            "payload": dict(self.payload),
        }


@dataclass(frozen=True)
class EvidenceEdge:
    """不可变证据间关系边（去重 / 互证 / 解释 / 冲突 / 未决）。"""

    from_id: str
    to_id: str
    relation: EvidenceRelation
    reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "fromId": self.from_id,
            "toId": self.to_id,
            "relation": self.relation.value,
            "reason": self.reason,
        }


class EvidenceLedger:
    """单次双 PDF 比对全生命周期的不可变证据与关系边账本。"""

    def __init__(self) -> None:
        self._evidences: list[DifferenceEvidence] = []
        self._by_id: dict[str, DifferenceEvidence] = {}
        self._edges: list[EvidenceEdge] = []

    def record(
        self,
        diffs: list[dict[str, Any]],
        *,
        source_hint: str | None = None,
    ) -> list[str]:
        recorded_ids: list[str] = []
        for diff in diffs:
            if not isinstance(diff, dict):
                continue
            existing_ids = [
                str(eid) for eid in (diff.get("evidenceIds") or []) if str(eid) in self._by_id
            ]
            if existing_ids:
                recorded_ids.extend(existing_ids)
                continue
            ev_id = f"EV-{len(self._evidences) + 1:04d}"
            ev_dict = diff.get("evidence") if isinstance(diff.get("evidence"), Mapping) else {}
            kind = str(ev_dict.get("kind") or diff.get("diffType") or "")
            old_box = _copy_bbox(diff.get("oldBBoxPdf"))
            new_box = _copy_bbox(diff.get("newBBoxPdf"))
            item = DifferenceEvidence(
                evidence_id=ev_id,
                source=_infer_source(diff, source_hint=source_hint),
                method=str(diff.get("method") or ""),
                diff_type=str(diff.get("diffType") or ""),
                kind=kind,
                risk=str(diff.get("risk") or "low"),
                old_page=int(diff["oldPage"]) if diff.get("oldPage") is not None else None,
                new_page=int(diff["newPage"]) if diff.get("newPage") is not None else None,
                old_bbox_pdf=MappingProxyType(old_box) if old_box else None,
                new_bbox_pdf=MappingProxyType(new_box) if new_box else None,
                old_snippet=str(diff.get("oldText") or "")[:240],
                new_snippet=str(diff.get("newText") or "")[:240],
                payload=MappingProxyType(_sanitize_value(ev_dict) or {}),
            )
            self._evidences.append(item)
            self._by_id[ev_id] = item
            diff["evidenceIds"] = [ev_id]
            recorded_ids.append(ev_id)
        return recorded_ids

    def add_edge(
        self,
        from_id: str,
        to_id: str,
        relation: EvidenceRelation,
        reason: str = "",
    ) -> EvidenceEdge:
        edge = EvidenceEdge(
            from_id=str(from_id),
            to_id=str(to_id),
            relation=relation,
            reason=str(reason or "")[:300],
        )
        self._edges.append(edge)
        return edge

    def export_raw_evidences(self) -> list[dict[str, Any]]:
        return [ev.to_dict() for ev in self._evidences]

    def export_edges(self) -> list[dict[str, Any]]:
        return [edge.to_dict() for edge in self._edges]

    def export_unresolved_conflicts(self) -> list[dict[str, Any]]:
        return [
            edge.to_dict()
            for edge in self._edges
            if edge.relation in {EvidenceRelation.CONFLICTS_WITH, EvidenceRelation.UNRESOLVED}
        ]
