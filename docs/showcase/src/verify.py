"""Render and exercise the standalone HTML, then export and inspect the print PDF."""
import sys
from pathlib import Path

import pymupdf
from PIL import Image
from playwright.sync_api import sync_playwright

SHOWCASE = Path(__file__).resolve().parents[1]
WORK = Path(sys.argv[1]).resolve()
WORK.mkdir(parents=True, exist_ok=True)
URL = (SHOWCASE / "index.html").as_uri()
PAGES = 14


def montage(paths, target):
    tile = (480, 270)
    canvas = Image.new("RGB", (tile[0] * 4, tile[1] * 4), "#e5ebf4")
    for index, path in enumerate(paths):
        with Image.open(path) as shot:
            canvas.paste(shot.resize(tile, Image.Resampling.LANCZOS), (index % 4 * tile[0], index // 4 * tile[1]))
    canvas.save(target, quality=93)


def check_box(page):
    return page.evaluate("""() => {
      const section = document.querySelector('.slide.active');
      const main = section.querySelector('main');
      const max = section.querySelector('.source').getBoundingClientRect().top;
      const frame = section.getBoundingClientRect();
      return [...main.querySelectorAll('h1,h2,h3,p,figure,blockquote,.cover-art')].filter(el => {
        const b = el.getBoundingClientRect();
        const range = document.createRange();
        range.selectNodeContents(el);
        return b.bottom > max + 1 || b.left < frame.left - 1 || b.right > frame.right + 1 ||
          [...range.getClientRects()].some(text => text.right > frame.right + 1);
      }).map(el => [el.className, el.textContent.slice(0,45)]);
    }""")


with sync_playwright() as playwright:
    browser = playwright.chromium.launch(channel="chrome")
    for width, height in [(1920, 1080), (1366, 768)]:
        page = browser.new_page(viewport={"width": width, "height": height}, offline=True, reduced_motion="reduce")
        remote, errors = [], []
        page.on("request", lambda request: remote.append(request.url) if request.url.startswith(("http:", "https:")) else None)
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(URL + "#1")
        page.wait_for_function("document.fonts.status === 'loaded'")
        assert page.locator(".slide").count() == PAGES
        assert page.locator("#progress").evaluate("el => el.value") == 1
        page.keyboard.press("ArrowRight")
        assert page.locator("#page").inner_text() == "2 / 14"
        page.keyboard.press("Space")
        assert page.locator("#page").inner_text() == "3 / 14"
        page.reload()
        assert page.locator("#page").inner_text() == "3 / 14"
        page.goto(URL)
        assert page.locator("#page").inner_text() == "3 / 14"
        page.locator("#contents-button").click()
        assert page.locator("#contents[open] #contents-list li").count() == PAGES
        page.locator("#contents-list button").nth(6).click()
        assert page.locator("#page").inner_text() == "7 / 14"
        page.locator("#notes-button").click()
        assert "两张合成电子保单" in page.locator("#notes").inner_text()
        page.locator("#notes-button").click()
        page.locator(".slide.active [data-zoom]").click()
        assert page.locator("#zoom[open] img").evaluate("el => el.complete && el.naturalWidth > 1000")
        page.keyboard.press("Escape")
        assert page.locator("#zoom[open]").count() == 0
        page.evaluate("show(11, false)")
        page.locator('[data-scope]').nth(1).click()
        assert "7 条弃用警告" in page.locator("#zoom[open] p").inner_text()
        page.keyboard.press("Escape")
        page.locator("#full-button").click()
        page.wait_for_function("document.fullscreenElement !== null")
        page.locator("#full-button").click()
        page.wait_for_function("document.fullscreenElement === null")
        page.evaluate("window.print = () => { window.printInvoked = true }")
        page.locator("#print-button").click()
        page.wait_for_function("window.printInvoked")
        page.add_style_tag(content="#controls { visibility: hidden !important; }")
        files = []
        for i in range(PAGES):
            page.evaluate("(i) => show(i, false)", i)
            page.wait_for_function("document.fonts.status === 'loaded'")
            assert page.locator(".slide.active img").evaluate_all("images => images.every(img => img.complete && img.naturalWidth)")
            problems = check_box(page)
            if problems:
                raise AssertionError(f"{width}x{height}, page {i+1}: {problems}")
            shot = WORK / f"html-{width}-{i+1:02}.png"
            page.screenshot(path=shot, animations="disabled")
            files.append(shot)
        montage(files, WORK / f"html-{width}-montage.jpg")
        assert not remote and not errors, (remote, errors)
        print(f"PASS: {width}x{height}, 14 pages offline, navigation, persistence, notes, zoom, fullscreen and print command")
        page.close()

    page = browser.new_page(viewport={"width": 1920, "height": 1080}, offline=True, reduced_motion="reduce")
    page.goto(URL + "?export")
    page.wait_for_function("document.fonts.status === 'loaded'")
    page.pdf(path=SHOWCASE / "presentation.pdf", print_background=True, prefer_css_page_size=True)
    portable = WORK / "standalone.html"
    portable.write_bytes((SHOWCASE / "index.html").read_bytes())
    page.emulate_media(reduced_motion="no-preference")
    page.goto(portable.as_uri() + "#7")
    page.wait_for_function("document.fonts.status === 'loaded'")
    assert page.locator(".slide.active img").evaluate("img => img.complete && img.naturalWidth > 1000")
    assert page.evaluate("""() => {
      show(7);
      return document.querySelector('.slide.active main').getAnimations().some(a => a.animationName === 'appear');
    }""")
    print("PASS: portable single-file copy and transition animation")
    browser.close()

with pymupdf.open(SHOWCASE / "presentation.pdf") as pdf:
    assert len(pdf) == PAGES
    files = []
    for i, page in enumerate(pdf):
        assert abs(page.rect.width / page.rect.height - 16 / 9) < .001
        assert len(page.get_text().strip()) > 65
        assert "‹" not in page.get_text()
        shot = WORK / f"pdf-{i+1:02}.png"
        page.get_pixmap(matrix=pymupdf.Matrix(.5, .5), alpha=False).save(shot)
        files.append(shot)
    montage(files, WORK / "pdf-montage.jpg")
    assert "1,320.00" in pdf[6].get_text()
    print("PASS: PDF with 14 16:9 pages and selectable text")
