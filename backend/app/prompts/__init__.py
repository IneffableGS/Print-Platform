"""Load the AI-base task prompts saved in this package.

Scene shells under ``scenes/`` are pasted into 瑞博士 and are not sent at call time.
Task files under ``tasks/`` are the text placed in ``articleContent``.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

_SLOT = re.compile(r"<<([A-Za-z0-9_]+)>>")

_ROOT = Path(__file__).resolve().parent
_TASKS = _ROOT / "tasks"
_SCENES = _ROOT / "scenes"


@dataclass(frozen=True)
class RenderedPrompt:
    title: str
    body: str


def render(name: str, **tokens: str) -> RenderedPrompt:
    """Fill ``<<token>>`` slots. JSON braces in the prompt are left untouched."""
    path = _TASKS / f"{name}.txt"
    if not path.is_file():
        raise FileNotFoundError(f"缺少任务提示词：{path.name}")
    raw = path.read_text(encoding="utf-8")
    lines = raw.splitlines()
    if not lines or not lines[0].startswith("TITLE:"):
        raise ValueError(f"{path.name} 首行必须是 TITLE:")
    title = lines[0][len("TITLE:") :].strip()
    body = "\n".join(lines[1:]).strip()

    def fill(text: str) -> str:
        def replace(match: re.Match[str]) -> str:
            key = match.group(1)
            if key not in tokens:
                raise ValueError(f"{path.name} 缺少提示词槽位 {key}")
            return tokens[key]

        return _SLOT.sub(replace, text)

    title = fill(title).strip() or "保险合同页面"
    body = fill(body)
    return RenderedPrompt(title=title[:80], body=body)


def prompt_revision() -> str:
    """Change when any saved task prompt changes, so recognition cache does not reuse it."""
    digest = hashlib.sha256()
    for path in sorted(_TASKS.glob("*.txt")):
        digest.update(path.name.encode("utf-8"))
        digest.update(path.read_bytes())
    return digest.hexdigest()[:12]


def scene_shell(name: str) -> str:
    path = _SCENES / f"{name}.txt"
    if not path.is_file():
        raise FileNotFoundError(f"缺少场景壳：{path.name}")
    return path.read_text(encoding="utf-8").strip()
