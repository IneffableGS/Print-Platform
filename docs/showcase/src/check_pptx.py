"""Verify editable PowerPoint text and export each slide using PowerPoint on Windows."""
import sys
from pathlib import Path

import win32com.client
from PIL import Image
from pptx import Presentation

path = Path(sys.argv[1]).resolve()
work = Path(sys.argv[2]).resolve()
work.mkdir(parents=True, exist_ok=True)
deck = Presentation(path)
assert len(deck.slides) == 14
assert abs(deck.slide_width / deck.slide_height - 16 / 9) < .001
texts = []
for slide in deck.slides:
    text = "\n".join(s.text for s in slide.shapes if s.has_text_frame and s.text.strip())
    assert len(text) > 65, text
    texts.append(text)
assert "1,320.00" in texts[6]
assert "XML" in texts[5]
assert "59" in texts[11] and "83" in texts[11]
assert sum(1 for slide in deck.slides for shape in slide.shapes if shape.has_text_frame and shape.text.strip()) > 100
for index in (0, 4, 5, 6, 9):
    assert any(shape.shape_type == 13 for shape in deck.slides[index].shapes)
app = win32com.client.Dispatch("PowerPoint.Application")
presentation = app.Presentations.Open(str(path), ReadOnly=True, Untitled=False, WithWindow=False)
try:
    for i in range(1, len(deck.slides) + 1):
        presentation.Slides(i).Export(str(work / f"pptx-{i:02}.png"), "PNG", 1920, 1080)
finally:
    presentation.Close()

out = Image.new("RGB", (1920, 1080), "#e5ebf4")
for i in range(len(deck.slides)):
    with Image.open(work / f"pptx-{i+1:02}.png") as shot:
        assert shot.size == (1920, 1080)
        out.paste(shot.resize((480, 270), Image.Resampling.LANCZOS), ((i % 4) * 480, (i // 4) * 270))
out.save(work / "pptx-montage.jpg", quality=93)
print("PASS: 14 editable slides opened and rendered in Microsoft PowerPoint")
