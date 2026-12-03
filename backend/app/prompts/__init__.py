"""Load the AI-base task prompts saved in this package.

Scene shells under ``scenes/`` are pasted into 瑞博士 and are not sent at call time.
Task files under ``tasks/`` are the text placed in ``articleContent``.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_SLOT = re.compile(r"<<([A-Za-z0-9_]+)>>")

_ROOT = Path(__file__).resolve().parent
_TASKS = _ROOT / "tasks"
_SCENES = _ROOT / "scenes"
_POLICIES = _ROOT / "policies"


@dataclass(frozen=True)
class RenderedPrompt:
    title: str
    body: str


def _render_raw(raw: str, source_name: str, **tokens: str) -> RenderedPrompt:
    lines = raw.splitlines()
    if not lines or not lines[0].startswith("TITLE:"):
        raise ValueError(f"{source_name} 首行必须是 TITLE:")
    title = lines[0][len("TITLE:") :].strip()
    body = "\n".join(lines[1:]).strip()

    def fill(text: str) -> str:
        def replace(match: re.Match[str]) -> str:
            key = match.group(1)
            if key not in tokens:
                raise ValueError(f"{source_name} 缺少提示词槽位 {key}")
            return tokens[key]

        return _SLOT.sub(replace, text)

    title = fill(title).strip() or "保险合同页面"
    body = fill(body)
    return RenderedPrompt(title=title[:80], body=body)


def render(name: str, **tokens: str) -> RenderedPrompt:
    """Fill ``<<token>>`` slots. JSON braces in the prompt are left untouched."""
    safe_name = re.sub(r"[^A-Za-z0-9_-]", "", name or "")
    path = (_TASKS / f"{safe_name}.txt").resolve()
    if not safe_name or not path.is_relative_to(_TASKS.resolve()) or not path.is_file():
        raise FileNotFoundError(f"缺少任务提示词：{name}")
    return _render_raw(path.read_text(encoding="utf-8"), path.name, **tokens)


def render_policy_prompt(
    doc_type: str,
    task: str,
    *,
    version: int = 1,
    **tokens: str,
) -> tuple[RenderedPrompt, str]:
    """Load policy-namespaced prompt (`policies/<doc_type>/<task>.v<version>.txt`) with task fallback."""
    safe_doc = re.sub(r"[^A-Za-z0-9_-]", "", doc_type or "") or "generic_doc"
    safe_task = re.sub(r"[^A-Za-z0-9_-]", "", task or "") or "semantic_diff"
    candidate = _POLICIES / safe_doc / f"{safe_task}.v{int(version)}.txt"
    if candidate.is_file():
        raw_bytes = candidate.read_bytes()
        prompt = _render_raw(raw_bytes.decode("utf-8"), str(candidate.relative_to(_ROOT)), **tokens)
        return prompt, hashlib.sha256(raw_bytes).hexdigest()[:16]
    fallback = _TASKS / f"{safe_task}.txt"
    if fallback.is_file():
        raw_bytes = fallback.read_bytes()
        prompt = _render_raw(raw_bytes.decode("utf-8"), fallback.name, **tokens)
        return prompt, hashlib.sha256(raw_bytes).hexdigest()[:16]
    raise FileNotFoundError(f"缺少策略提示词：{safe_doc}/{safe_task}.v{version}.txt")


def get_policy_prompt_meta(
    doc_type: str,
    task: str = "semantic_diff",
    *,
    version: int = 1,
) -> dict[str, Any]:
    safe_doc = re.sub(r"[^A-Za-z0-9_-]", "", doc_type or "") or "generic_doc"
    safe_task = re.sub(r"[^A-Za-z0-9_-]", "", task or "") or "semantic_diff"
    candidate = _POLICIES / safe_doc / f"{safe_task}.v{int(version)}.txt"
    target = candidate if candidate.is_file() else (_TASKS / f"{safe_task}.txt")
    if not target.is_file():
        return {"docType": safe_doc, "task": safe_task, "version": version, "promptHash": ""}
    return {
        "docType": safe_doc,
        "task": safe_task,
        "version": int(version),
        "path": target.relative_to(_ROOT).as_posix(),
        "promptHash": hashlib.sha256(target.read_bytes()).hexdigest()[:16],
    }


def prompt_revision() -> str:
    """Change when any saved task prompt changes, so recognition cache does not reuse it."""
    digest = hashlib.sha256()
    for path in sorted(_TASKS.glob("*.txt")):
        digest.update(path.name.encode("utf-8"))
        digest.update(path.read_bytes())
    return digest.hexdigest()[:12]


def scene_shell(name: str) -> str:
    safe_name = re.sub(r"[^A-Za-z0-9_-]", "", name or "")
    path = (_SCENES / f"{safe_name}.txt").resolve()
    if not safe_name or not path.is_relative_to(_SCENES.resolve()) or not path.is_file():
        raise FileNotFoundError(f"缺少场景壳：{name}")
    return path.read_text(encoding="utf-8").strip()
