"""Build the six direction slides using the installed Huashu presentation shell."""
import base64
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ASSETS = ROOT.parent / "assets"
SKILL = Path(sys.argv[1])
SHELL = (SKILL / "assets/deck_index.html").read_text(encoding="utf-8")
CSS = (ROOT / "samples.css").read_text(encoding="utf-8")


def asset(name, mime):
    value = base64.b64encode((ASSETS / name).read_bytes()).decode()
    return f"data:{mime};base64,{value}"


logo = asset("rui-insurance-logo.jpg", "image/jpeg")
evidence = asset("ui-evidence.png", "image/png")
art = """<svg viewBox="0 0 930 740" class="art" aria-label="两份文档的对应字段与差异位置示意图" role="img">
 <defs><pattern id="grid" width="40" height="40" patternUnits="userSpaceOnUse"><path d="M40 0H0V40" fill="none" stroke="currentColor" opacity=".15"/></pattern></defs>
 <path fill="url(#grid)" d="M0 0H930V740H0z"/>
 <g fill="none" stroke="currentColor" stroke-width="2">
  <path d="M73 110h290l55 55v429H73z M363 111v55h55 M512 110h290l55 55v429H512z M802 111v55h55"/>
  <path opacity=".7" d="M113 230h210m-210 48h263m-263 48h235m-235 106h207m-207 48h257M552 230h210m-210 48h263m-263 48h235m-235 106h207m-207 48h257"/>
  <path d="M374 378h188" stroke-dasharray="7 9"/>
  <path class="signal" d="M107 351h268v55H107z M546 351h268v55H546z"/>
 </g>
 <g fill="currentColor" font-size="26" font-weight="600"><text x="73" y="655">基准文档</text><text x="512" y="655">目标文档</text></g>
</svg>"""

brand = f'<div class="brand"><img src="{logo}" alt="瑞众保险"><span>瑞智核芯 • 通用文档比对</span></div>'
cover = f"""{brand}<main><div class="headline">
<h1>PDF 对比<br>验证系统</h1>
<p>让双版文档的差异有据可查</p>
</div>{art}</main><footer>系统介绍与建设进展<span>2026 年 12 月</span></footer>"""
case = f"""{brand}<main><div class="headline">
<h1>一处保费差异<span>两侧都有证据</span></h1>
<div class="amount"><strong>1,200.00</strong><span>→</span><strong>1,320.00</strong><small>元</small></div>
<p>双版并排，差异可定位到原页。复核时可以同时查看字段值和文档上下文。</p>
</div><figure><img src="{evidence}" alt="真实工作台中两份合成电子保单的原页和保费差异"><figcaption>本地工作台实拍，使用合成电子保单</figcaption></figure>
</main>"""

for index, label in enumerate(("发布舞台", "证据专刊", "流程图谱"), 1):
    directory = ROOT / f"dir-{index}"
    (directory / "slides").mkdir(parents=True, exist_ok=True)
    shell = re.sub(r"window\.DECK_MANIFEST = \[.*?\];", """window.DECK_OVERVIEW = 'grid';
  window.DECK_MANIFEST = [
    { file: "slides/01.html", label: "系统封面" },
    { file: "slides/02.html", label: "保费差异与定位" },
  ];""", SHELL, flags=re.S)
    shell = re.sub(r"<title>.*?</title>", f"<title>{label}｜PDF 对比验证系统</title>", shell)
    for page, (kind, content) in enumerate((("cover", cover), ("case", case)), 1):
        (directory / f"slides/{page:02}.html").write_text(f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><title>{label}</title><style>{CSS}</style></head>
<body><section class="slide d{index} {kind}">{content}</section></body></html>""", encoding="utf-8")
    (directory / "index.html").write_text(shell, encoding="utf-8")
