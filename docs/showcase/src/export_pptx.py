"""Adapt Huashu's rendered export for embedded images and editorial page rules."""
import importlib.util
import re
import sys
from pathlib import Path
from types import SimpleNamespace

from playwright.sync_api import sync_playwright
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_CONNECTOR
from pptx.util import Inches, Pt

SHOWCASE = Path(__file__).resolve().parents[1]
skill = Path(sys.argv[1]).resolve()
work = Path(sys.argv[2]).resolve()
work.mkdir(parents=True, exist_ok=True)
spec = importlib.util.spec_from_file_location("huashu_render", skill / "scripts/pptx_from_rendered.py")
exporter = importlib.util.module_from_spec(spec)
spec.loader.exec_module(exporter)

query = exporter.JS.replace("t, op, fs:", "t, op, family: cs.fontFamily, fs:")
query = query.replace("const onlyInline =", "const onlyInline = cs.display !== 'flex' &&")
query = query.replace(
    "x: own ? bb.left - pb.left : base.x, w: own ? bb.width : base.w,",
    "x: own ? bb.left - pb.left : base.x + px(cs.paddingLeft) + px(cs.borderLeftWidth), "
    "w: own ? bb.width : base.w - px(cs.paddingLeft) - px(cs.paddingRight) - px(cs.borderLeftWidth) - px(cs.borderRightWidth),"
)
query = query.replace(
    "if (painted || bdw > 0)",
    """const sides = ['Top','Right','Bottom','Left'].map(side =>
      [px(cs['border'+side+'Width']), cs['border'+side+'Color']]);
    if (painted || sides.some(([width]) => width > 0))""",
).replace("kind: 'shape', bg, bdw, bdc:", "kind: 'shape', sides, bg, bdw, bdc:")


class ShowcaseBuilder(exporter.Builder):
    def set_run_font(self, run, data):
        family = data.get("family", "")
        east_asian = "SimSun" if "Noto Serif SC" in family else "Microsoft YaHei"
        self.cfg.font_ea = east_asian
        self.cfg.font_latin = "SimSun" if east_asian == "SimSun" else "Microsoft YaHei"
        super().set_run_font(run, data)

    def add_shape(self, slide, data):
        super().add_shape(slide, {**data, "bdw": 0})
        x, y, w, h = (data[key] for key in ("x", "y", "w", "h"))
        points = [(x,y), (x+w,y), (x+w,y+h), (x,y+h), (x,y)]
        for i, (width, color) in enumerate(data.get("sides", [])):
            if width <= 0:
                continue
            rgb, alpha = exporter.parse_color(color)
            if not rgb or not alpha:
                continue
            coordinates = points[i] + points[i+1]
            line = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, *(Pt(v * self.k) for v in coordinates))
            line.line.color.rgb = rgb
            line.line.width = Pt(width * self.k)


with sync_playwright() as playwright:
    browser = playwright.chromium.launch(channel="chrome")
    page = browser.new_page(viewport={"width": 1920, "height": 1080}, device_scale_factor=2, reduced_motion="reduce", offline=True)
    page.goto((SHOWCASE / "index.html").as_uri() + "?export")
    page.wait_for_function("document.fonts.status === 'loaded'")
    pages = page.evaluate(query, ".slide")
    backgrounds = page.locator(".slide").evaluate_all(
        "slides => slides.map(slide => getComputedStyle(slide).backgroundColor)"
    )
    for i, slide in enumerate(pages):
        slide_locator = page.locator(".slide").nth(i)
        image_index = 0
        for element in slide["els"]:
            kind = element["kind"]
            if kind == "img":
                target = slide_locator.locator("img").nth(image_index)
                image_index += 1
            elif kind == "svg":
                target = slide_locator.locator(element["tagName"]).nth(element["seq"])
            else:
                continue
            image = work / f"slide-{i+1:02}-{kind}-{image_index if kind == 'img' else element['seq']}.png"
            target.screenshot(path=image, omit_background=True, animations="disabled")
            element["file"] = str(image)
    browser.close()

wide = Presentation()
wide.slide_width = Inches(13 + 1/3)
wide.slide_height = Inches(7.5)
template = work / "wide.pptx"
wide.save(template)
base = work / "editable.pptx"
config = SimpleNamespace(
    asset_dir=str(work), html=str(SHOWCASE / "index.html"), template=str(template),
    layout=None, bg=None, skip_class=None, font_latin="Microsoft YaHei",
    font_ea="Microsoft YaHei", out=str(base),
)
ShowcaseBuilder(config).run(pages)
references = [page["ref"] for page in pages]
missing = exporter.verify_text(references, base)
assert not any(missing), missing

editable = Presentation(base)
notes = re.split(r"^## \d+ .+\n", (SHOWCASE / "speaker-notes.md").read_text(encoding="utf-8"), flags=re.M)[1:]
assert len(editable.slides) == len(notes) == 14
for slide, note, background in zip(editable.slides, notes, backgrounds):
    rgb, _ = exporter.parse_color(background)
    slide.background.fill.solid()
    slide.background.fill.fore_color.rgb = RGBColor(*rgb)
    slide.notes_slide.notes_text_frame.text = note.strip()
editable.save(SHOWCASE / "presentation.pptx")
print("PASS: editable text matches HTML, with speaker notes")
