from pathlib import Path

from app.prompts import render, scene_shell


_REPO = Path(__file__).resolve().parents[2]


def _norm(text: str) -> str:
    return text.replace("\r\n", "\n").strip()


def test_scene_shells_are_the_text_published_in_the_guide():
    doc = _norm((_REPO / "docs" / "ai-base-scene-prompts.md").read_text(encoding="utf-8"))
    for name in ("audit",):
        shell = _norm(scene_shell(name))
        assert shell in doc
        assert "={pageImage" not in shell
    assert "{pageImage}" not in scene_shell("audit")
    recognize = scene_shell("recognize").splitlines()
    assert recognize[-1] == "{pageImage}"
    assert not (_REPO / "backend" / "app" / "prompts" / "scenes" / "one_click.txt").exists()
    assert not (_REPO / "backend" / "app" / "prompts" / "tasks" / "one_click.txt").exists()


def test_task_prompts_render_without_leftover_slots():
    recognize = render(
        "recognize",
        page_number="5",
        section_line="参考章节分类：保险单明细",
        hint_block="该页PDF矢量文本极少或为空。",
    )
    assert recognize.title == "识别保险合同第 5 页"
    assert "第 5 页" in recognize.body
    assert "<<" not in recognize.body
    assert "data:image" not in recognize.body

    audit = render("page_audit", page_number="5", payload='{"pageNumber": 5}')
    assert audit.title == "第 5 页语义核对"
    assert "语义核对" in audit.body
    assert "不做 XML 三方核对" in audit.body

    final = render("final_verify", payload="{}")
    assert final.title == "核心字段矩阵复核"
    assert "PASS" in final.body and "FAIL" in final.body
