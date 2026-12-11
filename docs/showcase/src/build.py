"""Build the standalone showcase from checked-in text, styles and local assets."""
import base64
import html
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
SHOWCASE = HERE.parent
REPO = SHOWCASE.parents[1]


def data_url(path, mime):
    payload = base64.b64encode(path.read_bytes()).decode()
    return f"data:{mime};base64,{payload}"


def picture(name, alt, css=""):
    path = SHOWCASE / "assets" / name
    mime = "image/png" if path.suffix == ".png" else "image/jpeg"
    return f'<img class="{css}" src="{data_url(path, mime)}" alt="{html.escape(alt)}">'


def figure(name, alt, caption, css=""):
    return f'<figure class="{css}" data-zoom>{picture(name, alt)}<figcaption>{caption}</figcaption></figure>'


def row(title, copy):
    return f'<div class="row"><h3>{title}</h3><p>{copy}</p></div>'


def lane(label, title, copy):
    return f'<div class="lane"><p class="label">{label}</p><h3>{title}</h3><p>{copy}</p></div>'


def path(items, css=""):
    count = len(items)
    svg = '<svg class="route-line" viewBox="0 0 1600 120" preserveAspectRatio="none" aria-hidden="true">' \
        '<path d="M0 62H1592m-17-13 17 13-17 13" fill="none" stroke="currentColor" stroke-width="2"/></svg>'
    return f'<div class="route {css}" style="--count:{count}">{svg}' + "".join(
        f'<div class="route-step"><p class="label">{label}</p><h3>{title}</h3><p>{copy}</p></div>'
        for label, title, copy in items) + '</div>'


logo = picture("rui-insurance-logo.jpg", "瑞众保险", "brand-logo")
notes = re.split(r"^## \d+ .+\n", (SHOWCASE / "speaker-notes.md").read_text(encoding="utf-8"), flags=re.M)[1:]
slides = []
titles = []


def slide(chapter, title, content, source, css="", kicker=""):
    number = len(slides)
    titles.append(title.replace("<br>", ""))
    title_html = f'<h1 id="title-{number+1}">{title}</h1>'
    summary = f'<p class="lead">{kicker}</p>' if kicker else ""
    slides.append(f'''<section class="slide {css}" aria-labelledby="title-{number+1}">
      <header class="masthead"><p>瑞智核芯 • 通用文档比对</p><p>{chapter}</p></header>
      <main>{title_html}{summary}{content}</main>
      <footer class="source"><p>{source}</p></footer>
    </section>''')


slide("建设进展汇报", "PDF 对比<br>验证系统", f'''
 <div class="cover-message">
   <p>让双版文档的差异有据可查</p>
   <div class="logo-line">{logo}</div>
 </div>
 <svg class="cover-art" viewBox="0 0 760 650" role="img" aria-label="基准文档与目标文档的对应差异">
  <defs><pattern id="paper-grid" width="28" height="28" patternUnits="userSpaceOnUse">
    <path d="M28 0H0V28" stroke="#d9e4f0" stroke-width="1" fill="none"/></pattern></defs>
  <path d="M4 2h752v646H4z" fill="url(#paper-grid)"/>
  <path d="M52 92h231l48 48v363H52z M427 92h231l48 48v363H427z" fill="#f9fafc" stroke="#18385e" stroke-width="2"/>
  <path d="M283 92v49h48M658 92v49h48M90 199h149m-149 48h194m-194 48h161m-161 99h182m-182 47h156M465 199h149m-149 48h194m-194 48h161m-161 99h182m-182 47h156" fill="none" stroke="#6c89a7" stroke-width="2"/>
  <path d="M78 317h224v51H78zM453 317h224v51H453z" fill="none" stroke="#d2042d" stroke-width="3"/>
  <path d="M302 342h151" stroke="#d2042d" stroke-width="2" stroke-dasharray="6 6"/>
  <g font-family="'Noto Sans SC', sans-serif" font-size="25" fill="#18385e"><text x="52" y="558">基准文档</text><text x="427" y="558">目标文档</text></g>
 </svg>''', "系统介绍与建设进展　｜　2026 年 12 月", "cover")

slide("业务背景", "双系统出件，需要统一核验标准", '''
 <div class="paired">
   <div><p class="label">基准文档</p><h2>旧链路出件</h2><p>打印服务商回传的电子保单 PDF</p></div>
   <svg viewBox="0 0 116 88" aria-hidden="true"><path d="M0 44h116M48 36l-9 8 9 8m20-16 9 8-9 8" fill="none" stroke="currentColor" stroke-width="2"/></svg>
   <div><p class="label">目标文档</p><h2>新链路出件</h2><p>打印平台生成的电子保单 PDF</p></div>
 </div>
 <div class="bottom-statement"><strong>同一份业务内容</strong><p>按统一的字段、条款、版式与证据口径核查。</p></div>
 ''', "电子保单打印核验场景", kicker="在平台迁移或版本回归时，用同一套标准核查两边的出件。")

slide("业务痛点", "把复核时间留给业务判断", '''
 <div class="editorial-grid">
   <blockquote>差异在哪里？<br>对业务有什么影响？</blockquote>
   <div class="rule-stack">
 ''' + row("逐页寻找", "分页和换行一变，人工需要先找到对应内容。")
     + row("分辨影响", "数值、日期和条款变动需要回到原文核实。")
     + row("移交复核", "页码、前后值与处理记录需要一起交接。") + '''
   </div>
 </div>''', "业务痛点为场景分析，工时收益待试点测量")

slide("解决方案", "两种核验入口，一套验收台账", '''
 <div class="converge">
   <div class="ingress">
 ''' + lane("手动对比", "一次比对，现场复核", "从工作台上传双版 PDF，直接定位证据。")
     + lane("批量任务", "按来源配对，按任务执行", "支持手动触发或配置定时调度。") + '''
   </div>
   <svg viewBox="0 0 180 450" aria-hidden="true"><path d="M0 95h80v260H0M80 225h94m-17-14 17 14-17 14" fill="none" stroke="currentColor" stroke-width="2"/></svg>
   <div class="archive"><p class="label">核验结果与证据</p><h2>验收台账</h2><p>查看结论、差异明细与复核记录。</p></div>
 </div>''', "系统流程示意")

slide("工作台与上传", "从材料就绪到复核归档", f'''
 <div class="split capture">
   <div class="rule-stack">
     {row("上传双版", "明确基准与目标，选择文档类型。")}
     {row("执行比对", "双侧齐备后，查看一致性裁定和覆盖记录。")}
     {row("确认并归档", "定位差异，复核后留存。")}
   </div>
   {figure("ui-workbench.png", "真实上传入口，基准文档与目标文档均待上传", "当前工作台上传入口")}
 </div>''', "本地隔离实例，当前源码构建")

slide("核心字段矩阵", "核心字段逐项核对", f'''
 <div class="matrix-layout">
   <div class="matrix-main">
     <div class="matrix-labels"><p>双 PDF 核对矩阵</p></div>
     {figure("ui-matrix.png", "当前双 PDF 核对矩阵实拍", "实拍为双 PDF 矩阵，使用合成保单")}
   </div>
   <div class="rule-stack">
     {row("当前工作台", "实际展示基准 PDF 与目标 PDF 的抽取值及核对结果。")}
     {row("XML 三方逻辑", "XML × 旧平台 PDF × 新平台 PDF 的核对逻辑已有测试覆盖。")}
     {row("后续接入", "当前手动入口接收两份 PDF。XML 业务接入仍待验收。")}
   </div>
 </div>''', "核对口径以当前工作台和后端矩阵为准")

slide("差异与原文证据", "一处保费差异，两侧都有证据", f'''
 <div class="demo-head">
   <div class="amount"><strong>1,200.00</strong><span>→</span><strong>1,320.00</strong><small>元</small></div>
   <p>全页比对裁定<strong>不一致</strong></p>
 </div>
 <div class="demo-content">
   {figure("ui-evidence.png", "基准和目标页面均标记保费变化，右侧列出前后数值", "合成电子保单实拍", "evidence-image")}
   <div class="rule-stack">
     {row("定位到原页", "两侧显示对应页和数值变化的位置。")}
     {row("对照前后值", "差异侧栏列出基准值和目标值。")}
     {row("结合两种口径", "同一案例的核心字段统计显示一致。")}
   </div>
 </div>''', "示例金额均为合成数据")

slide("识别与检测", "覆盖不足时进入复核", path([
    ("读取", "提取内容", "原生文本与结构优先，必要时本地 OCR。"),
    ("对齐", "找到对应页", "结合文档结构处理分页与重排。"),
    ("检测", "定位差异", "文本、表格、印章与图像、二维码及签章对象。"),
    ("裁定", "保留覆盖状态", "覆盖不足时标记需复核或无法判定。"),
]) + '''
 <div class="bottom-statement"><strong>每项结论有检查范围</strong><p>识别失败、对齐不确定等情况由覆盖记录说明。</p></div>''',
 "检测链路示意", kicker="通过健康检查的原生页优先检查局部视觉区域，复杂页升级为全页视觉检查。")

slide("企业 AI 基座", "让 AI 辅助解释核心字段疑点", '''
 <div class="ai-layout">
   <div class="rule-stack">
 ''' + row("提交前", "只选择允许的矩阵疑点，并掩码敏感字段值。")
     + row("返回后", "校验本次请求关联、字段集合和状态，再展示建议。")
     + row("形成结论", "确定性规则结合检测证据与覆盖状态决定裁定。") + '''
   </div>
   <div class="ai-boundary"><p class="label">发送给企业 AI 基座</p><h2>脱敏矩阵文本</h2>
     <p>文档类型、字段、两侧值、核对状态</p>
     <div class="inner-rule"><p class="label">留在本地</p><p>PDF 原文、页图与 OCR</p></div>
   </div>
 </div>''', "真实企业 AI 场景待内网验收")

slide("批量与调度", "批量任务追踪待配对，支持失败续跑", f'''
 <div class="batch-capture">
   {figure("ui-batch-results.png", "两份合成文档的批量处理明细，一份完成比对且检出差异，一份缺旧件进入待补齐", "本地批量实拍，使用合成材料及对象存储替身")}
   <div class="rule-stack">
     {row("触发", "手动执行或按配置定时调度。")}
     {row("配对", "按文档标识读取两侧材料，缺一侧记为待补齐。")}
     {row("续跑", "中断后可接续，失败项可重试。执行成功仍可检出业务差异。")}
   </div>
 </div>''', "本地批次完成一份比对、一份待补齐；真实定时跑批待内网验收")

slide("运行架构与追溯", "隔离执行，留存证据", '''
 <div class="architecture">
   <div class="arch-column">
     <p class="label">材料来源</p><h3>青云对象存储</h3><h3>Oracle 回传查询</h3><p>可按配置使用 MySQL 回传来源。</p>
   </div>
   <svg viewBox="0 0 90 88" aria-hidden="true"><path d="M2 44h85m-12-11 12 11-12 11" fill="none" stroke="currentColor" stroke-width="2"/></svg>
   <div class="arch-column core">
     <p class="label">鉴权与任务编排</p><h3>工作台与 FastAPI</h3><h3>隔离的比对子进程</h3><p>单文档独立执行，批量按槽隔离。</p>
   </div>
   <svg viewBox="0 0 90 88" aria-hidden="true"><path d="M2 44h85m-12-11 12 11-12 11" fill="none" stroke="currentColor" stroke-width="2"/></svg>
   <div class="arch-column">
     <p class="label">状态与证据</p><h3>应用库与审计</h3><h3>结果及差异证据</h3><p>生产主库采用 MySQL；本地验证使用 SQLite。</p>
   </div>
 </div>
 <div class="bottom-statement"><strong>源 PDF 只读</strong><p>通过结果记录查看判定与处理过程；使用离线部署方案落地。</p></div>
 ''', "逻辑架构，真实数据源和目标主机待内网验收")

slide("建设进展", "已有可复现的本地验证", '''
 <div class="test-results">
   <div data-scope="前端 npm test，共 59 项通过。覆盖 XML 核对工具、PDF 解析与界面逻辑。"><p class="label">前端测试</p><strong>59</strong><p>通过，覆盖字段核对及界面逻辑。</p></div>
   <div data-scope="后端执行 4 个定向测试文件，共 83 项通过、7 条弃用警告。测试使用内存 SQLite 与测试替身。"><p class="label">后端定向测试</p><strong>83</strong><p>通过，覆盖差异、AI 边界与调度。</p></div>
   <div class="test-detail"><p class="label">浏览器实操</p><h3>合成保单核对</h3><p>跑通上传、差异识别与原页定位。</p></div>
 </div>
 <div class="bottom-statement"><strong>离线就绪</strong><p>内网真实来源、基座、部署主机及真实保单需各自验收。</p></div>
 ''', "2026 年 12 月 11 日重跑，数字为通过的测试用例数")

slide("业务价值与试点", "用试点验证业务收益", '''
 <div class="measurements">
   <div><h3>复核耗时</h3><p>从看到差异到完成业务确认，按同源样本对照。</p></div>
   <div><h3>差异闭环</h3><p>跟踪首次检出、复测与关闭，记录可定位的证据。</p></div>
   <div><h3>配对进度</h3><p>跟踪待补齐项与超期情况，定位材料缺口。</p></div>
 </div>
 <div class="bottom-statement"><strong>统一样本与检查口径</strong><p>先建立可对照的试点数据，再评估工时与推广收益。</p></div>
 ''', "建议试点指标，当前暂无生产收益统计")

slide("下一阶段", "以真实样本和目标环境完成验收", path([
    ("联调", "确认真实来源", "验证对象存储、数据库回传与企业 AI 场景。"),
    ("回归", "核查真实保单", "用授权样本验证字段、差异、证据及覆盖。"),
    ("试点", "评估推广范围", "验证调度、续跑、主机运行与试点指标。"),
], "closing-route") + '''
 <div class="bottom-statement"><strong>建议先验实电子保单</strong><p>再按文档类型评估产品说明书与其他 PDF 场景。</p></div>
 ''', "依据内网验收交接清单安排验证", "closing")


def bundled_fonts(text):
    points = {ord(c) for c in text}
    fonts = []
    families = {"noto-sans-sc": {"400"}, "noto-serif-sc": {"600"}, "inter": {"600"}}
    for folder, weights in families.items():
        repo_dir = REPO / "public" / "fonts" / folder
        for rule in re.findall(r"@font-face\s*\{[^}]+\}", (repo_dir / "result.css").read_text()):
            weight = re.search(r"font-weight:\s*(\d+)", rule).group(1)
            if weight not in weights:
                continue
            limits = re.search(r"unicode-range:\s*([^;]+)", rule).group(1)
            matching = False
            for interval in limits.split(","):
                bounds = interval.strip()[2:].split("-")
                low, high = int(bounds[0], 16), int(bounds[-1], 16)
                if any(low <= code <= high for code in points):
                    matching = True
                    break
            if matching:
                rule = re.sub(r"url\(([^)]+)\)", lambda m: f"url({data_url(repo_dir / m.group(1), 'font/woff2')})", rule)
                fonts.append(rule.replace("font-display: swap", "font-display: block"))
    return "\n".join(fonts)


if __name__ == "__main__":
    import json

    assert len(slides) == len(notes) == 14
    pages = "\n".join(slides)
    shell = (HERE / "shell.html").read_text(encoding="utf-8")
    style = (HERE / "showcase.css").read_text(encoding="utf-8")
    script = (HERE / "deck.js").read_text(encoding="utf-8")
    fonts = bundled_fonts(pages + shell + "".join(notes) + script)
    licenses = "\n\n".join(p.read_text(encoding="utf-8-sig") for p in sorted((SHOWCASE / "assets" / "font-licenses").glob("*.txt")))
    assert licenses.count("SIL OPEN FONT LICENSE") >= 3
    substitutions = {
        "/*FONTS*/": fonts, "/*STYLE*/": style, "<!--SLIDES-->": pages,
        "/*NOTES*/": json.dumps([note.strip() for note in notes], ensure_ascii=False),
        "/*TITLES*/": json.dumps(titles, ensure_ascii=False), "/*SCRIPT*/": script,
        "<!--LICENSES-->": f"<!--\n{licenses.replace('--', '—')}\n-->",
    }
    for marker, value in substitutions.items():
        shell = shell.replace(marker, value)
    (SHOWCASE / "index.html").write_text(shell, encoding="utf-8")
