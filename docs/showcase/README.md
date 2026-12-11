# PDF 对比验证系统汇报

正式版采用 B「证据专刊」，共 14 页，含逐页讲稿，现场讲解约 13 分钟。

| 文件 | 使用方法 |
| --- | --- |
| [HTML 放映版](index.html) | 双击或用 Chrome、Edge 打开。可单独拷贝此文件到离线设备，字体、截图和脚本均已内嵌。 |
| [PDF 汇报材料](CIVS.pdf) | 14 页 16:9 静态版，文字可选择和搜索。 |
| [可编辑 PPTX](presentation.pptx) | 标题、正文、数字和规则线为 PowerPoint 对象，截图与 SVG 图形为图片，并附逐页备注。使用宋体和微软雅黑进行 PowerPoint 排版。 |
| [逐页讲稿](speaker-notes.md) | 含每页建议讲解内容和时间。 |

方向键和空格翻页，Home 和 End 跳至首尾，目录可直达页面。点击「全屏」或按 F 开关全屏。按 N 展开备注，点击实拍截图可放大，点击第 12 页的测试数字可查看口径。打印按钮打开浏览器打印，预制 PDF 可直接分发。若浏览器禁用了页面全屏功能，可用 F11。

工作台截图来自当前源码的本地隔离实例，案例使用合成材料。当前已完成本地与离线验证，真实业务来源、企业 AI 场景、目标部署环境和真实保单回归仍在内网验收范围。

## 维护与复现

- 修改 [页面内容及构建入口](src/build.py)、[样式](src/showcase.css)、[放映交互](src/deck.js)或[逐页讲稿](speaker-notes.md)，从仓库根目录执行 `python docs/showcase/src/build.py`。构建时读取项目已有字体文件，使用时不依赖仓库。
- `python docs/showcase/src/verify.py <临时验证目录>` 执行浏览器验收、生成 PDF 并渲染检查，需要 Python Playwright、Chrome、Pillow、PyMuPDF。
- `python docs/showcase/src/export_pptx.py <Huashu Design目录> <临时导出目录>` 从浏览器坐标生成 PPTX。用 `python docs/showcase/src/check_pptx.py docs/showcase/presentation.pptx <临时验证目录>` 验证可编辑文字并通过 Microsoft PowerPoint 导出逐页检查图。分别需要 python-pptx 和 Windows PowerPoint、pywin32。
- 设计与证据见 [DESIGN.md](DESIGN.md)、[CONTENT.md](CONTENT.md)、[EVIDENCE.md](EVIDENCE.md)、[polish-log.md](polish-log.md)。

## 初稿档案

- [A 发布舞台](design-demos/dir-1/index.html)使用深蓝与大幅实拍，适合会议室讲解。
- [B 证据专刊](design-demos/dir-2/index.html)使用冷白杂志式版面，适合阅读及传阅。
- [C 流程图谱](design-demos/dir-3/index.html)使用浅蓝网格与横向主图，适合讲解核验路径。

初稿放映需保留各方向子目录。另见[品牌资产](brand-spec.md)和[方向筛选](design-demos/directions.md)。
