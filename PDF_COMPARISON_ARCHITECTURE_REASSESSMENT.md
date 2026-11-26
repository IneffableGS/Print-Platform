# PDF Comparison System — 架构重新审视与多引擎智能协同战略评估报告

> **审计性质**：READ-ONLY / ZERO-WRITE 架构事实审计、外部建议评审与多引擎架构收敛  
> **审计对象**：`Print-Platform`（保险电子保单及通用多版本 PDF 比对与排障工作台）  
> **审计基线**：基于当前仓库实际源代码、依赖配置、测试代码与运行链路的静态核查（未修改任何源码、配置、依赖或数据库，未调用外部模型服务）  
> **修订记录**：v1.5（2026-11-27）— **完成默认主数据库切换至 MySQL 8.0+ 与单合同跑批 `ProcessPoolExecutor` 独立子进程池隔离架构落地，并将剩余非阻断潜在风险纳入 `development-log.md` 与 `/roadmap` 待办提醒持续跟踪**（支持 `max_tasks_per_child=8` 内存定额回收、`BATCH_ITEM_TIMEOUT_SECONDS` 超时硬强杀卡死子进程且不波及同批健康合同、MySQL `GET_LOCK` 跨实例分布式触发锁，以及 `scripts/migrate_sqlite_to_mysql.py` 历史数据幂等迁移工具）。  
> **v1.4（2026-11-26）** — **完成真实企业保单（`oldContracts/` 60–128 页）PDF 对比与多合同并发批量任务全链路审计、实测与缺陷修复**：
>   - **PDF 对比引擎**：修复 0 宽/0 高细矢量线（hairline）IoU=0 导致重存 12 页真实合同产生 `174` 条误报的问题（降至 `0` 条）；修复图文混排页 `charCount >= 120` 跳过混合 OCR 且 32×32 缩略图 + 整页 SSIM 稀释导致嵌入扫描图金额变更（`100,000 -> 500,000`）三层同时漏报的缺陷（现精准检出 `numeric/high`）；修复表格单列改名丢弃全部列名对齐的问题；补齐跨页续表全页视觉屏蔽框；新增字节相同多页快检（60 页 `57.87s -> 0.49s`）、`DocumentSession` 同 `xref` 图像缓存与高 DPI 降采样复用、以及视觉像素相同页快路跳过 ORB+ECC 配准（12 页 `17.25s -> 0.14s`）。
>   - **批量任务可靠性**：修复 `batch_concurrency=3` 下因未及时提交事务 + SQLite DEFERRED→WRITE 锁升级导致的 `database is locked` 实测崩溃；修复可选核心字段双侧均空被记为 `BOTH_DIFF` 导致 5 份真实样本合同中 3 份自身比对误判 `FAIL` 的问题；修复默认 `pdf/` 与 `pdf/old/` 前缀嵌套导致旧合同漏入新合同扫描的缺陷；修复运行中取消因 ORM 身份缓存漏检、`RUNNING -> SKIPPED` 状态机报错及 `work/` 文件滞留问题；补齐同前缀并发防重入（`409`）、S3 线程安全、单合同超时与心跳、后台线程异常兜底、findings 重复计数去重，以及启动时 `pdf_compare_tasks` 中断回收。
>   - **v1.3（2026-11-25）**：**P0 + P1 + P2 + P3 核心架构改造已落地实施**，全程保留离线 `PaddleOCR`（`200 DPI` + `_OCR_LOCK` + 乱码/混排路由 + OCR 表格回流），补齐 `DocumentSession` 单次打开与渲染 LRU 缓存、`pypdfium2` 可选渲染通道、旋转与尺寸归一化、`XY-Cut` 多栏阅读顺序、全句字体/颜色/加粗检测、`Content Anchor` 分段顺延对齐、`ORB/SIFT RANSAC + ECC` 级联图像配准、通用/合并单元格/匈牙利算法/跨页续表拼接、视觉哈希多模态页配对与拆合页流式 Diff、`?async=true` 异步对比与取消、三因子校准置信度、受控 `SemanticVerifier` 与终验硬护栏，并扩展 `PDF-Compare-Bench` 至 13 类场景用例。  
> **v1.2（2026-11-25）**：经项目决策确认：**保留 `PaddleOCR` 作为默认离线 OCR 引擎**（通过增加全局推理线程锁、将 OCR/QR 渲染升至 `200 DPI`、补齐乱码/图文混排路由及 OCR 表格回流进行工程加固，不切换至 `RapidOCR`），其余架构设计与 P0 止血修复方案全部采纳并进入实施。  
> **v1.1（2026-11-25）**：整合对外部大模型“五层架构与算法选型建议”的逐项客观评审结论，吸收合理设计（五层分层心智模型、内容锚点分段对齐、局部视觉特征比对、VLM 仅限复杂图形与语义复核），否决与本项目不适配的过度堆砌（CPU 离线环境下直接并列引入 PaddleOCR-VL / MinerU / Docling 及锁定 Qwen3-VL），并收敛为带动态路由门控与融合防线的最终目标架构。

---

## 1. Executive Summary

### 1.1 核心结论

`Print-Platform` 当前已经具备一个**可用的确定性 PDF 对比内核（`backend/app/services/pdf_compare/`）**以及完善的质检治理外围（台账、白名单豁免、证据裁剪、对象存储批量调度、验收看板）。但从架构事实来看，系统当前处于明显的**“多轨割裂（Split-Brain）+ 重复解析渲染 + 评测基线失真”**状态：

1. **四套互不贯通的解析/比对流水线并存**：后端全量引擎（`pdf_compare/engine.py`）、批量大文档快速模式（`batch_verify.py:_fast_compare_large_pdf_bytes`，`>16` 页触发）、批量正则字段抽检（`batch_verify.py:_extract_core_checks`）和前端浏览器对比（`pdfBrowser.ts` + `pageElements.ts` + `pdfReconciler.ts` + `localOcr.ts`）各自独立解析 PDF、独立产出差异，前端甚至直接将不同管线的差异数简单相加（`baseCmp.diffCount + engDiffs.length`），导致重复告警、漏报盲区和口径分裂。
2. **存在高危静默漏报（Fail-Safe 破口）**：在批量路径中，当两份 PDF 总页数 `> 16` 页（真实保险合同通常 20–90 页）时，系统自动切换至 `_fast_compare_large_pdf_bytes()`。该函数跳过表格、矢量、图片、视觉、OCR 和二维码检测，并将每页 `imageCount`、`drawingCount` 硬编码为 `0`；若输入为多页扫描件/纯图 PDF，`match_pages()` 会将无文字且无图元记录的页面误判为空白页一对一匹配，最终可能返回 **`verdict = "一致"`（静默假通过）**。
3. **违反“确定性优先、模型辅助”原则的局部反模式**：前端 `src/config/newContractRecognizer.ts` 将新旧合同识别引擎硬编码为 `'model_scene'`，导致点击「本页核对 / 全部页核对」时绕过 `pageHasReliableVectorText()` 门控，强制将清晰原生矢量页渲染为 216 DPI PNG 发给 AI 基座（`GLM-5.3-Flash`）；而在后端，真正的扫描页 OCR 却运行在极低分辨率（`96 DPI`）、无线程锁的 CPU 版 `PaddleOCR` 上，且 OCR 结果不进入表格重建。
4. **重复打开与渲染严重**：同一对 PDF 在一次完整手工/批量流程中最多被 `PyMuPDF` / `pdfplumber` / `PDF.js` 重复打开 **6–8 次**，同一页图像被重复光栅化 **2–4 次**。
5. **评测体系严重虚高**：文档中引用的「第五阶段标注样本 Precision/Recall」（`backend/tests/test_pdf_compare_metrics.py`）仅包含 **5 个由 PyMuPDF 代码生成的 1 页玩具合成样例**，零覆盖扫描件、OCR、二维码、多栏、合并单元格、跨生成器版式漂移及大页数批量快速模式；且主单测引用的真实样例 PDF `public/assets/aistudio/202611120000654091_dc4c682b.pdf` 在仓库中已缺失。

### 1.2 对五个终极架构问题的直接回答

| 终极问题 | 基于代码与技术调研的明确回答 |
|---|---|
| **1. 当前 PDF 对比系统真正的能力边界在哪里？** | **可靠覆盖**：同源或近同源生成的、单栏为主的、≤8 页/份（双份 ≤16 页）的原生数字 PDF 文本替换/增删、简单保单年度规则表、纯位移视觉差及页面级增删换序。<br>**不可靠/盲区**：双份 >16 页批量合同（退化为纯文本快比且扫描件会假通过）；含乱码 `ToUnicode`/CID 映射损坏的原生 PDF；图文混排页（少量页眉/水印文字即完全跳过 OCR）；多栏排版（阅读顺序交错）；复杂合并单元格/无框线/跨页表；扫描倾斜/缩放/不同生成器重采样图片（SHA-256 误报率接近 100%）；密集矢量图表（>80 路径仅比总数 ±5%）；语义等价与图表数值理解。 |
| **2. 哪些问题应该由确定性代码解决，哪些必须由文档模型或 VLM 辅助？** | **确定性代码负责（主干）**：原生文本/字体/坐标提取、乱码与页面画像检测（`ToUnicode` 健康度/文本密度/图元覆盖率）、页面对齐、数值/日期/ID 规范化比对、规范化文本 Diff、有线表格几何解析、条码/二维码解码（`zxing-cpp`）、图像几何配准（ORB/AKAZE + Affine + ECC）、连通域视觉差定位、证据绑定与白名单治理。<br>**专用 Document AI / OCR 模型负责（补充）**：扫描页与损坏字体页文字识别（**保留离线 `PaddleOCR` 并加固为 200 DPI + 线程锁 + 混排 ROI**）、复杂多栏阅读顺序与版面分区（`PP-DocLayout` / `Docling`）、无线/合并单元格表格结构重建（`SLANeXt` / `TableFormer`）。<br>**多模态 VLM / LLM 负责（最后 5% 辅助与解释）**：统计图表/流程图语义抽取、视觉相似但业务语义不同的高风险差异复核、面向业务人员的差异归因解释；**严禁作为主解析器，严禁脱离原始坐标/文本证据独立裁决**。 |
| **3. 如何实现多引擎协作，同时避免冗余、冲突和过度复杂化？** | 收敛为**带动态路由门控的五层架构（Layer 1 摄取与路由 → Layer 2A/2B 异构双轨解析至统一 IR → Layer 3 页/锚点/几何三级对齐 → Layer 4 七维确定性差异检测 → Layer 5 融合、局部语义复核、Fail-Safe 与报告）**。所有引擎共享单次打开句柄与多分辨率渲染缓存；采用**层级证据归属与空间语义融合（Evidence-Attributed Spatial-Semantic Fusion）**而非多数投票，像素热力图仅保留“无法被已检出文本/表格/图元差异解释的残差视觉区（Residual Visual Diff）”，并明确拒绝在同一层级并列堆叠同类重型框架（如同时混装 PaddleOCR-VL、MinerU 与 Docling）。 |
| **4. 如何用真实数据证明新架构优于现有架构？** | 废弃 5 个玩具样例的自嗨指标，按**解析层 / 局部能力层 / 端到端对比层**分层建立 `PDF-Compare-Bench`（覆盖 8 类文档与 12 类可控变异，至少 120 对文档、>600 个带页码+BBox+语义类别的 Ground Truth 差异），在相同数据集上跑 **7 组消融对照实验**（Baseline → Native → OCR/DocAI → CV → Native+OCR → Native+OCR+CV → Native+OCR+CV+VLM），以 **Critical Change Recall、Entity/Span F1、False Positive Rate、BBox IoU、P95 延迟与单文档成本** 做硬门禁，无净收益的引擎直接否决。 |
| **5. 什么是当前最值得实施的最小改造方案？** | **P0 最小闭环（保留加固版 `PaddleOCR`，零新增 GPU 模型）**：① 消除 `_fast_compare_large_pdf_bytes` 静默假通过破口并统一全量/批量管线；② 单次打开 `PyMuPDF` 提取 + 伪粗体去重 + 修复后端页面类型识别（引入乱码检测与图文混排 ROI 路由）并保留 `PaddleOCR`（升级 `200 DPI` + 线程安全锁 `_OCR_LOCK` + OCR 表格回流）；③ 修复图片感知哈希 `dHash + 局部 SSIM` 比较、升级 `ECC Euclidean` 配准与多连通域 `Residual Visual Masking` 去重融合；④ 修复前端硬编码强制 VLM 调用与前后端 Diff 重复计数，清理明文硬编码凭证与恢复样例测试。仅此最小改造即可在 **零新增模型包**下消除最严重的致命漏报与跨生成器误报。 |

---

## 2. Current Architecture Truth Map

本节完全依据代码实际实现绘制，不采信 README/设计文档中的规划陈述。

### 2.1 系统端到端调用链总览

```mermaid
flowchart TD
    subgraph Frontend["前端浏览器 (React + Vite + pdfjs-dist + Tesseract.js)"]
        UP["上传 old.pdf / new.pdf (src/App.tsx)"]
        PJS["pdfBrowser.ts: parsePdfArrayBuffer (PDF.js 全量解析 + 3x jsQR)"]
        FE_EL["pageElements.ts: extractPageElementsFromVector & comparePageElements"]
        FE_REC["pdfReconciler.ts: reconcileThreeWay (15核心字段正则)"]
        FE_OCR["localOcr.ts (Tesseract.js) 或 /api/v1/pdf/recognize-page (强制走 model_scene)"]
        UI["RealPdfDualViewer.tsx (diffCount = baseCmp.diffCount + engDiffs.length)"]
    end

    subgraph BackendManual["后端手工比对链路 (/api/v1/pdf-compare/tasks)"]
        API_PC["api/v1/pdf_compare.py -> pdf_compare_store.py: run_task"]
        ENG["pdf_compare/engine.py: compare_pdf_bytes"]
        EXT["extract.py: PyMuPDF(Pass1) -> pdfplumber(Pass2) -> graphics.py PyMuPDF(Pass3)"]
        OQR["ocr_qr.py: PyMuPDF(Pass4) 96DPI -> zxing-cpp + PaddleOCR(CPU无锁)"]
        MAT["match.py: rapidfuzz 全页文本相似度 O(M*N)"]
        TDF["text_diff.py: DP序列对齐 + 原始pt偏移 + 首span字体"]
        TBL["tables.py: PyMuPDF/text-grid/pdfplumber + 保单年度键对齐"]
        GRP["graphics.py: 矢量IoU(>80退化总数) + 图片SHA256"]
        VIS["visual.py: PyMuPDF(Pass5) 96DPI -> ECC平移配准 -> SSIM/单全局BBox/热力图"]
    end

    subgraph BackendBatch["后端批量对象存储链路 (batch_runner.py -> batch_pipeline.py -> batch_verify.py)"]
        PRB["_probe_pdf (Pass0)"]
        BR{"old_cnt + new_cnt <= 16?"}
        FAST["_fast_compare_large_pdf_bytes (纯文本快比, 图元/表格/视觉/OCR/QR全跳过)"]
        CORE["_extract_core_checks (Pass6 PyMuPDF words + 15正则)"]
        IGN["ignore_rules.py: 字段/区域白名单豁免"]
        FVER["final_verify.py: AI基座 audit 场景 或 规则降级"]
        CROP["evidence_crop.py: crop_record_evidence (Pass7 PyMuPDF 2x裁剪)"]
    end

    UP --> PJS --> FE_EL --> UI
    PJS --> FE_REC --> UI
    PJS --> FE_OCR --> FE_EL
    UP -->|"POST /pdf-compare/tasks"| API_PC --> ENG --> UI
    ENG --> EXT --> OQR --> MAT
    MAT --> TDF
    MAT --> TBL
    MAT --> GRP
    MAT --> VIS

    PRB --> BR
    BR -->|"是 (<=16页)"| ENG
    BR -->|"否 (>16页, 真实保单主路径)"| FAST
    ENG --> CORE
    FAST --> CORE
    CORE --> IGN --> FVER --> CROP
```

### 2.2 模块级能力事实审计矩阵（A–F 维度）

#### A. PDF 输入与预处理

| 审计项 | 实际实现路径与符号 | 真实行为与算法 | 事实局限 / 缺陷 |
|---|---|---|---|
| PDF 打开与头校验 | `backend/app/services/pdf_compare/extract.py:21-34` (`open_document`) | 强制要求 `data.startswith(b"%PDF")`，用 `pymupdf.open(stream=data, filetype="pdf")` 打开；检查 `doc.is_encrypted`（仅尝试空密码 `authenticate("")`）与 `page_count < 1`；文件大小限制 `40MB`（`pdf_compare_store.py:16`）。 | 合法 PDF 允许前 1024 字节内出现 `%PDF-` 魔数（部分老平台前置 BOM/空白行），`startswith(b"%PDF")` 会误拒；无 PDF 结构损坏修复或降级渲染机制。 |
| PDF 类型识别与扫描件区分 | `extract.py:157`（后端）；`pageElements.ts:61-74, 856-878`（前端） | **后端**：仅以 `textExtractable = len(normalize_text(raw_text)) > 0` 布尔判定。<br>**前端**：检查 `vectorCharCount < 60`、`readableCharacterRatio < 0.62`（识别 Inspire/Quadient 损坏 `ToUnicode` 乱码）、重复水印覆盖检测。 | **前后端严重不一致**：后端无乱码检测、无图文混排检测！哪怕扫描页仅有 2 个字符的页码/水印，后端即判定 `textExtractable=True`，**完全跳过 OCR**。 |
| 页面渲染 | `visual.py:17-22` (`_render_page`)；`evidence_crop.py:135-139`；`pdfBrowser.ts:266-325` | 后端视觉与 OCR/QR 共用 `RENDER_DPI = 96`（`scale = 96/72 = 1.333`）；证据裁剪使用 `scale = 2.0`（144 DPI）；前端 `pdfBrowser.ts` 识别渲染用 `scale = 3.0`（216 DPI，上限 4096px）。 | 后端 OCR 和 QR 解码复用 96 DPI 严重失真（细小中文条款字体仅 8–11px）；同一页在 `ocr_qr.py` 和 `visual.py` 中重复渲染两次。 |
| 页面尺寸与旋转处理 | `extract.py:147-152`；`batch_verify.py:500-507` | `extract.py` 记录 `width/height/rotation`，但未做跨版本页面尺寸归一化；`batch_verify.py:_extract_pages_text()` 对 `words` 应用了 `page.rotation_matrix` 变换，但 `extract.py` 未做此处理。 | 新旧 PDF 尺寸不同（如 A4 vs Letter 或缩放打印）时，`text_diff.py` 直接比较原始 PDF 点坐标（pt），`visual.py` 直接 `cv2.resize` 强制拉伸，导致版式偏移与像素误报。 |
| 图片提取与元数据 | `extract.py:173-187`；`graphics.py:59-95` (`extract_images`) | 元数据仅取 `format/title/creator/producer`；图片通过 `page.get_images(full=True)` + `get_image_rects(xref)` + `Pixmap` 转 PNG 后算 SHA-256。 | `extract_page()` 先调一次 `get_images(full=True)` 计数，`enrich_document_graphics()` 重新 `pymupdf.open` 又调一次完整提取；图片只算字节级 SHA-256，不提取色彩空间/DPI/感知哈希。 |
| 异常与损坏文件处理 | `extract.py:13-34`；`engine.py:31-35, 199-204`；`pdf_compare_store.py:91-130` | 单文件读取失败返回 `failed_document()`，引擎级异常捕获后强制置 `verdict = "无法判定"`，`status = "failed"`，**不会误判为一致**。 | 整体 fail-safe 设计正确，但在批量快速模式（`batch_verify.py:_fast_compare_large_pdf_bytes`）中此保护被破坏（见第 4 节）。 |

#### B. 文档内容解析

| 审计项 | 实际实现路径与符号 | 真实行为与算法 | 事实局限 / 缺陷 |
|---|---|---|---|
| 原生文字提取 | `extract.py:97-164` (`extract_page`)；`batch_verify.py:491-532` (`_extract_pages_text`) | 后端主引擎用 `page.get_text("dict")` 提取 block → line → span，按 `。！？；;\n` 切分 clause 并回映 span bbox。批量核心字段抽检另用 `get_text("words")` + 行聚类 + 伪粗体多描边去重。 | `extract.py` **未实现伪粗体/重叠字去重**（部分老打印引擎如 Inspire 会双描边打印加粗文字，导致提取出重复字符如「保保单单号号」）；切句依赖 `\n`，不同平台换行点不同即造成 clause 错位。 |
| 字体、字号与颜色 | `extract.py:47-57, 83-92`；`text_diff.py:225-255` | span 层提取了 `font/size/color/flags`，但 clause 层只取 `fonts[0]` 和 `sizes[0]`（首个 span），且 **`color` 和 `flags`（粗体/斜体）提取后从未被任何模块比较**。 | 同一句话后半段字体、字号、加粗、文字颜色（如红字风险提示变黑字）变化完全漏报。 |
| OCR 处理 | `ocr_qr.py:45-74, 115-180`（后端）；`localOcr.ts`（前端）；`vision.py`（AI 基座） | 后端加载 `backend/vendor/paddleocr/` 下离线 **PP-OCRv4** 模型（`ch_PP-OCRv4_det_infer` + `ch_PP-OCRv4_rec_infer` + `ch_ppocr_mobile_v2.0_cls_infer`），CPU 推理，`score < 0.5` 过滤；`RapidOCR` 仅有死函数 `_rapidocr_engine_retained_unused()`。前端降级为浏览器 `Tesseract.js (chi_sim+eng)`（无外网时语言包拉取失败）。 | ① 96 DPI 渲染喂给 OCR；② 全局 `_OCR` 单例无锁，在 `batch_runner.py` 多线程（`batch_concurrency=2`）下存在并发竞争风险；③ OCR 产出直接覆盖 `page["blocks"]`，**后续不再执行表格检测**；④ 未保留置信度统计用于降级提示。 |
| 表格检测与结构识别 | `tables.py:128-301` (`collect_page_tables`, `supplement_pdfplumber`) | 三级串联：PyMuPDF `find_tables(strategy="lines")` → 自定义 `_from_blocks`（要求每行 span 数量完全一致且 x0 对齐 ≤12pt）→ 若无表且 `blocks >= 4` 调 `find_tables(strategy="text")` → 若仍无表且 `_looks_tabular`（必须同时满足 `years >= 2` 且 `amounts >= 2`）才调 `pdfplumber`。 | ① `_looks_tabular` 强绑定“保单年度+金额”，通用财务报表/产品明细表/核保问卷表直接绕过 `pdfplumber`；② `_from_blocks` 无法处理合并单元格、空单元格、单元格内换行；③ 不支持跨页续表拼接；④ 扫描页完全无表格识别。 |
| 图片与二维码识别 | `graphics.py:59-95`；`ocr_qr.py:77-112` (`_decode_qr`)；`pdfImagePlacement.ts` | 后端用 `zxing-cpp` 对 96 DPI 整页渲染图解码条码/二维码；前端用 PDF.js operator list 解析 CTM 矩阵区分印章/签名/二维码候选，并用 `jsQR` 在 3x 渲染图上解码。 | 后端 96 DPI 对高密度二维码解码率低；后端不支持区分印章/签名/背景图/图表，且未解码或识别图片中的统计图表内容。 |
| 矢量图形提取 | `graphics.py:33-56` (`extract_drawings`) | `page.get_drawings()` 提取每条 path 的 `bbox/stroke/fill/width/type/items_count`，过滤小于 `0.5pt` 的微路径。 | 未过滤表格边框线（与表格 Diff 重复）；不分析路径拓扑/几何形状/坐标系/图表数据系列；>80 条路径直接退化为全页计数摘要。 |
| 页面布局分析与阅读顺序 | `extract.py:144`；`pageElements.ts:106-193` | 后端：`blocks.sort(key=lambda item: (item["bbox"][1], item["bbox"][0]))` 纯 Y→X 排序，**无任何版面分区与多栏检测**。<br>前端：`arrangeOcrReadingOrder` 有简单 `x0 <= 42` 分栏逻辑，仅用于浏览器 OCR。 | 后端遇到双栏/三栏条款页、侧边栏+正文、竖排标题时，阅读顺序完全错乱，引发连锁文本误报。 |

#### C. 新旧 PDF 对齐

| 审计项 | 实际实现路径与符号 | 真实行为与算法 | 事实局限 / 缺陷 |
|---|---|---|---|
| 页面匹配与增删/换序 | `match.py:51-282` (`match_pages`) | 基于 `normText` 计算 `O(M*N)` 的 `0.7*fuzz.ratio + 0.3*fuzz.token_sort_ratio` 相似度矩阵，带 `-abs(i-j)*0.02` 位置惩罚；双向最佳且与次优差距 `>= 0.08` 判定 `one_to_one`；残余页尝试 1-to-2 `split_candidate` / 2-to-1 `merge_candidate`；通过确信对的新页号单调性检测 `reordered`（`text_diff.py:392-419`）。 | ① 仅依赖文本相似度，**纯图页/扫描 OCR 失败页/高矢量页无法跨页号匹配**（仅盲按 `i == j` 配对，插删一页即全盘错位）；② 长文档（如 50 页）做 `2500` 次整页字符串编辑距离开销大；③ `split/merge` 候选被标为 `confident=False`，**完全不做内容比对**，跨页重排页变成漏报盲区。 |
| 页面坐标归一化 | `text_diff.py:15-24` (`_pct`) | 仅在输出 `oldBBox`/`newBBox` 时转为百分比，内部比对（位移判断、矢量/图片 IoU）全部使用**原始未归一化 PDF pt 坐标**。 | 不同页面尺寸（如 A4 `595×842` vs Letter `612×792`）或不同页边距时，IoU 和位移判断全面失准。 |
| 文本/表格/图像区域匹配 | `text_diff.py:126-173` (`_align`)；`tables.py:426-444`；`graphics.py:117-136` | 文本：一维阅读顺序 DP 编辑距离对齐。<br>表格：表头/行签名/年度集合 Jaccard 匹配表，再按列名 fuzzy(≥0.72) 与保单年度键（或整行精确签名）匹配。<br>图片/矢量：原始 bbox IoU 贪心匹配（阈值 0.35 / 0.40）。 | ① 文本对齐无二维空间约束，换行/分块变动即碎片化；② 无键列（非保单年度表）表格只要改 1 个单元格就整行失配；③ 图片/矢量仅靠原始 IoU，轻微版式下移（>50%高度）即全部误判为“缺失+新增”。 |
| 扫描偏移与旋转校正 | `visual.py:49-75` (`_register`) | `cv2.findTransformECC(..., cv2.MOTION_TRANSLATION, 50 iters)` 纯二维平移配准。 | **不支持旋转（Skew）、缩放（Scale）、仿射/透视变形（Affine/Homography）**；对大位移（>15–20px）极易不收敛并静默回退为未配准图像 `(0.0, 0.0)`；且配准结果只用于算 `ssimAfter`，不回传给文本/表格/图元坐标对齐。 |

#### D. 差异检测（7 大维度审计）

| 差异类型 | 实现文件与函数 | 输入 / 输出 | 核心算法 | 主要局限 | 自动化测试覆盖 |
|---|---|---|---|---|---|
| **Text Diff** | `text_diff.py:diff_matched_pages` | 确信 1:1 页的 clauses → `numeric`/`business_content`/`text` | 一维 DP（`Levenshtein.normalized_distance`）+ 正则 Token 校验（金额/日期/≥6位ID）+ 业务词命中 | `O(U^2)` 复杂度；无多栏阅读顺序；换行差异易碎；只比首 span 字体不比颜色；`batch_verify.py` >16 页退化为 `difflib.SequenceMatcher` 且丢失 BBox | 有合成单测（`test_pdf_compare.py`），无多栏/长文/跨生成器测试 |
| **Layout Diff** | `text_diff.py:199-255`；`tables.py:566, 628`；`visual.py:204-231` | 匹配 clause 坐标/字体、行列序、ECC 位移 → `layout` / `technical` | 原始 pt 差 `> max(8, 1.5%H)` 报 `position`；首 span 字体/字号差 `>=0.8pt` 报 `font`；行列顺序变动报 `row_order`/`column_order`；ECC `dx/dy > 1.5px` 报 `visual_shift` | 未区分“整页统一边距偏移”与“局部元素重叠/截断/越界”；未检测文本截断（Clipping）或重叠（Overlap）；无版面元素类型变化检测 | 有单行位移与字号单测，无整页边距/截断/跨页重排测试 |
| **Table Diff** | `tables.py:diff_tables` | 每页提取表格列表 → `table_data` / `layout` | 表级 Jaccard 匹配 → 列名 fuzzy(0.72) → 行按 `year_key` 或精确行签名匹配 → 单元格文本/数值等价比较 | 严重依赖保单年度键；无合并单元格语义；非键表改一格报整行删+增；无跨页续表对齐；扫描页无表格检测 | 仅测 2×2 合成现金价值表，无复杂财务报表/合并单元格/跨页表测试 |
| **Image Diff** | `graphics.py:_diff_page_images` | PyMuPDF 嵌入图像对象 → `graphic` (`high`) | IoU≥0.35 配对 → PNG 字节流 SHA-256 精确相等比较 | **跨平台 PDF 生成器重压缩/改 DPI/换色彩空间即 100% 误报**；不支持内容相似度（pHash/SSIM/特征点）；不支持图片平移超 IoU 阈值匹配 | 仅测 8×8 红蓝纯色块，无真实压缩/印章/Logo/图表测试 |
| **Vector Graphics Diff** | `graphics.py:_diff_page_drawings` | PyMuPDF drawings 列表 → `graphic` (`medium`) | ≤80 条按 IoU≥0.40 比 `stroke/fill/width`（截断前 40 条）；>80 条仅比总数差 ≤5% 且并集 IoU≥0.85 | 密集矢量页（流程图、统计图、复杂表格线、矢量印章）存在严重漏报与误报；不与表格线去重 | 仅测单个矩形位移，无统计图/矢量印章/密集路径测试 |
| **Pixel / Visual Diff** | `visual.py:compare_visual` | 96 DPI 整页光栅图 → `graphic` (`visual_content`) / `layout` (`visual_shift`) + 前后热力图 PNG | 手写 Gaussian SSIM + MAD + ECC 平移配准 + 固定像素阈值 18 取全页极值单框 `_bbox_from_mask` | 96 DPI 过低；全局单框把多处差异合成整页大框；字体抗锯齿微差易触发 `SSIM<0.97` 误报；不与文本/表格/图元 Diff 去重 | 仅测单行位移生成热力图，无抗锯齿/扫描噪声/局部篡改测试 |
| **Semantic Diff** | `vision.py:audit_page`；`final_verify.py:final_verify_with_ai` | 前端页元素摘要（截断 1500 字）或 15 核心字段 `checks` → `CONSISTENT`/`MINOR_DIFF`/`CRITICAL_DIFF` 或 `PASS`/`FAIL`/`PENDING_RETEST` | 调用内网 AI 基座 `GLM-5.3-Flash`（`audit` 场景，纯文本不传图） | **与 `pdf_compare` 主引擎完全脱节**；输入被静默截断（`excerpt[:1500]`, `_CONTENT_LIMIT=9999`）；无证据回溯校验；默认仅审 15 个正则字段而非整份文档差异 | 仅有 HTTP mock 单测（`test_model_scene.py`），无真实语义准确率评测 |

#### E. 结果融合与报告

| 审计项 | 实际实现路径 | 真实状态 |
|---|---|---|
| 多引擎结果融合 | `engine.py:299-336` | **无融合机制，仅 `diffs.extend(...)` 线性拼接**！唯一局部去重是 `text_diff.py:_inside_table()` 过滤落在表格框内的文本。文本/矢量/图片/视觉之间完全无去重。 |
| 重复差异与冲突判断 | `engine.py:299-336`；`RealPdfDualViewer.tsx:343-349` | **严重重复与冲突**：① 后端内：一处文字/图片/表格改动可同时触发 `text`/`table_data` + `pymupdf-drawing`/`pymupdf-image` + `opencv-visual` 三重告警；② 前后端间：`RealPdfDualViewer.tsx` 将前端 `comparePageElements` 与后端 `engineTask.diffs` 直接累加；③ 批量模式：`checksSnapshot`（15 字段正则）与 `compareDiffs`（引擎输出）分别计入 `summarize_unexempted_diff_counts`（`ignore_rules.py:498`），同一字段差异被双计！ |
| 原始证据保留与定位 | `text_diff.py:52-85`；`evidence_crop.py`；`pdf_compare_store.py` | 后端 `diffs` 保留 `oldPage/newPage/oldBBox/newBBox/oldBBoxPdf/newBBoxPdf/oldText/newText/method/evidence`，落盘原件（TTL 7天）及独立裁剪截图 `.data/evidence/{record_id}/`（最多 60 张）。**缺口**：`visual_content` 仅单一全局框；批量快速模式 >16 页时 `difflib` 路径 BBox 为 `None`（`batch_verify.py:333-334`）。 |
| 置信度与复核机制 | `engine.py:191-215`；`pdf_compare_store.py:207-227` | 差异 `confidence` 全为**代码硬编码魔数**（`0.93/0.92/0.90/0.88/0.86/0.84/0.82/0.80/0.78`），未经任何概率校准，也未参与融合或结论决策。复核状态（`unreviewed/confirmed/rejected`）与机器结论分离存储，设计良好。 |
| 差异分类与严重度 | `text_diff.py:39-49`；`ignore_rules.py:490-496` | 后端引擎输出 `diffType`（9类）+ `risk`（`high/medium/low`）；台账层映射为 `blocker/major/minor`；白名单（`ignore_rules`）支持字段级与页码+归一化区域豁免，命中后标 `exempted` 不删除审计记录，设计合理。 |

#### F. 工程质量与隐性债务

1. **多套并行重复代码**：核心保险字段正则提取与规范化在 `backend/app/services/batch_verify.py`（行 26–699）和 `src/utils/pdfReconciler.ts`（行 112–653）及 `src/utils/pageElements.ts`（行 202–227）中**复制粘贴维护了三份几乎相同但细节漂移的代码**。
2. **重复解析与重复渲染**：单次手工双版本比对 + 归档触发多达 6–8 次文档解析（`PDF.js` + `PyMuPDF` × 4–5 + `pdfplumber`）。
3. **单点依赖与隐蔽耦合**：
   - 强依赖 `PyMuPDF`（AGPL-3.0 协议风险，详见第 6、13 节）；
   - AI 视觉与终验强绑定内网私有化 `瑞博士场景接口` + `GLM-5.3-Flash`，且**内网 IP（`10.0.131.90`）与 `clientKey`/`clientSec` 明文硬编码**在 `backend/app/services/model_scene.py:75-85`；
   - `POST /api/v1/pdf-compare/tasks` 为**同步阻塞接口**（`pdf_compare.py:13`），大文件或触发 CPU PaddleOCR 时会长时间占用工作线程并引发 HTTP 超时。
4. **未完成/死代码/已漂移能力**：
   - `rapidocr-onnxruntime` 在 `pyproject.toml` 声明但在 `ocr_qr.py:19` 仅为死函数；
   - `pypdfium2` 仅在批量 stub 测试分支 `_default_render_pdf_pages` 中引用，生产真链路从未调用；
   - `backend/app/services/batch_xml.py` 与 `src/utils/diffEngine.ts`（含硬编码样例 `DIFF-001..008`）属历史 XML 三方比对遗留，而 `PRODUCT.md` 与 `docs/architecture.md` 已明确系统“不涉及 XML 三方对比”；
   - `engine.py:286` 调用 `apply_ocr_and_qr(..., pairs=[])` 使 `ocr_qr.py:223-229` 成为死代码，随后在 `engine.py:291` 反向导入私有函数 `_diff_qr`；
   - `backend/tests/test_pdf_compare.py:12-18` 引用的 `public/assets/aistudio/202611120000654091_dc4c682b.pdf` 实际不存在于仓库，且 `tests/fixtures/pdf_compare_corpus/README.md` 声称的 `expected.json` 也不存在。

---

## 3. Existing Capabilities & Technical Debt

| 能力域 | 现状评级 | 真实已落地能力 | 核心技术债（代码级证据） |
|---|---|---|---|
| **基础工程治理（台账/白名单/审计/截图固化/S3调度）** | **高（成熟）** | 软删除回收站、多轮复测对比、`ignore_rules` 豁免、`.data/evidence/` 独立截图固化、断点续跑、看板分轨统计均已完整实现。 | 统计层将 `checks` 与 `compareDiffs` 简单求和（`ignore_rules.py:498`），易重复计数。 |
| **原生数字 PDF 单栏文本对比** | **中高（可用）** | PyMuPDF 提取 + NFKC/标点规范化 + 数值/日期/ID 敏感识别 + 坐标保留。 | 缺多栏阅读顺序（`extract.py:144`）、缺伪粗体重叠字去重、缺颜色/加粗/后半句字体比对、缺损坏 `ToUnicode` 乱码识别。 |
| **规则表格对比（现金价值表）** | **中（过拟合）** | 保单年度键对齐，区分数据差与行列序变化。 | `_looks_tabular` 强绑定保单年度（`tables.py:296`），非年度通用表与合并单元格、跨页续表基本失效。 |
| **页面结构匹配** | **中（仅文本）** | 支持增页、删页、换序、1↔2 拆合候选识别。 | 纯文本驱动，纯图/扫描页无视觉特征匹配；拆合页直接跳过内容比对。 |
| **扫描件与图片型 PDF 对比** | **低（有严重缺陷）** | 离线 vendored PP-OCRv4 CPU 可选运行，前端有 Tesseract.js 兜底。 | 96 DPI 过低；图文混排页跳过 OCR；CPU 无线程锁；OCR 后不建表；>16 页批量快速模式直接跳过 OCR 且可能**假通过**。 |
| **图片、矢量与视觉热力图** | **低（高误报/高漏报）** | 有配准前后 SSIM 与热力图持久化，不隐藏偏移的理念正确。 | 图片 SHA-256 跨生成器误报率 ~100%；>80 矢量路径退化为计数；ECC 仅平移不支持旋转/缩放；单全局 BBox；与文本/表格零融合去重。 |
| **多模态 AI / 语义核对** | **低（脱节且滥用）** | 内网 `GLM-5.3-Flash` 场景网关封装与 Token 自动刷新完整。 | 前端硬编码强制原生页走 VLM 识别（`newContractRecognizer.ts:8-9`）；后端主比对引擎未集成语义复核；明文硬编码凭证；无证据回查护栏。 |
| **自动化评测与测试体系** | **极低（失真）** | 存在基础单测与 API 集成测试。 | 验收指标测试仅 5 个玩具合成样本；真实样例 PDF 缺失；OCR/QR/批量大文档快比路径零测试覆盖。 |

---

## 4. Current Pipeline Weaknesses

基于上述事实审计，系统当前存在 **8 个根本性架构短板**（按风险严重度排序）：

1. **【P0 致命漏报】批量 >16 页快速模式破坏 Fail-Safe 契约**  
   `batch_verify.py:24` 定义 `_FAST_COMPARE_PAGE_THRESHOLD = 16`。超过 16 页（即每份 >8 页，覆盖绝大多数真实电子保单）时走 `_fast_compare_large_pdf_bytes()`：
   - 不提取 `imageCount`/`drawingCount`（硬编码 `0`，行 241–242），不跑表格/矢量/图片/视觉/OCR/QR；
   - 若旧新两份均为扫描页或图片型 PDF，`old_norms[i] == ""` 且 `imageCount == drawingCount == 0`，`match_pages()` 行 93–116 判定为「双方空白页一对一确信匹配」，`diffs` 为空，最终 `batch_verify.py:388` 直接输出 **`verdict = "一致"`**！
   - 即使是有原生文字的多页合同，快比模式也完全放弃了表格结构对齐、印章/二维码核对、图元与视觉差异检测，且行乘积 `> 2500` 时改用 `difflib` 丢失全部坐标（`None`）。

2. **【P0 高误报/漏报】页面类型判别过于粗糙，无法处理混排页与乱码字体页**  
   `extract.py:157` 仅用 `len(normalize_text(raw_text)) > 0` 判断是否需要 OCR：
   - **混排漏报**：扫描合同若带电子页眉/页脚/“UAT Only”水印/页码，`charCount > 0`，整页跳过 OCR，主体图像文字完全未参与文本与表格比对；
   - **乱码误判**：老打印平台（如 Inspire/Quadient，前端 `pageElements.ts:57` 已明确记载）常输出损坏的 `ToUnicode` CMap，PyMuPDF 提取出大量私有区/乱码字符，`textExtractable=True`，与打印平台清晰中文比对产生满屏垃圾差异，且绝不触发 OCR。

3. **【P0 严重误报】多引擎线性叠加、零融合去重**  
   - 后端：`engine.py` 顺序把 `text_diff`、`tables`、`graphics`、`visual`、`qr` 结果直接 `extend` 到同一列表。一次版式微调或字体替换可能同时产出 10 条 `technical/layout`、20 条 `pymupdf-drawing`、3 条 `pymupdf-image`（SHA-256 变化）和 1 条 `opencv-visual`（`high` 风险，直接把整份合同拉成 `存在异常`！）。
   - 前后端与批量：`RealPdfDualViewer` 与 `summarize_unexempted_diff_counts` 叠加不同引擎的计数，导致运营看板与复核人看到的差异数虚高。

4. **【P1 严重误报】跨平台 PDF 生成器差异引发系统性假阳性**  
   不同打印平台（例如打印服务商 VTS/Inspire vs 打印平台 iText/JasperReports/HTML-to-PDF）即使输出完全相同的业务内容，内部 PDF 结构天然不同：
   - 嵌入图像编码不同（JPEG Q85 vs FlateDecode / DPI 差异）→ `graphics.py` SHA-256 100% 误报 `high`；
   - 矢量表格线/矩形拆法不同（1 个 rect vs 4 条 line）→ `graphics.py` 误报；
   - 字体子集与抗锯齿栅格化微差 → `visual.py` 96 DPI SSIM 跌破 0.97 误报 `high`；
   - 换行断句点或页面尺寸差异 → `text_diff.py` 坐标/句读对齐分裂。

5. **【P1 精度瓶颈】96 DPI 渲染 + CPU 无锁 PaddleOCR + 丢弃表格结构**  
   OCR 与二维码解码被强绑定到 `visual.py` 的 `RENDER_DPI = 96`。中文 7–9pt 条款在 96 DPI 下汉字高度仅 9–12 像素，PP-OCRv4 极易把 `0/8/6`、`1/7`、`元/无` 识别错；二维码解码失败率飙升。同时多线程并发调用非线程安全的 PaddleOCR 存在崩溃隐患，且扫描页 OCR 文本从未进入表格识别器。

6. **【P1 几何能力受限】ECC 纯平移配准与全页单一 BBox**  
   `visual.py` 的 `MOTION_TRANSLATION` 无法应对扫描件常见的 0.5°–5° 倾斜（Skew）、缩放差异或透视畸变；且 `_bbox_from_mask` 把整页所有像素差异像素点取外接矩形，两处小差异会合并成覆盖 90% 页面面积的无效红框，无法用于精确高亮与证据裁剪。

7. **【P1 资源浪费与延迟】多轮重复解析与强制 VLM 识别**  
   同一 PDF 最多被打开解析 8 次；前端硬编码 `model_scene` 导致点击核对时对纯文本页也做 216 DPI PNG 编码并逐页串行调用大模型，既慢又贵且引入 VLM 幻觉风险。

8. **【P2 架构与合规风险】评测基线缺失 + AGPL-3.0 协议与硬编码密钥**  
   5 个合成用例无法衡量任何算法改进的真实增益；`PyMuPDF` 的 AGPL-3.0 协议对对外或商业分发存在传染风险；`model_scene.py` 硬编码内网凭证与 IP。

---

## 5. Benchmark & Dataset Analysis

### 5.1 公开学术与工业 Benchmark 调研全景

PDF 对比是一个**复合型多阶段系统任务**，不存在单一公开 Benchmark 能同时评测所有环节。必须严格区分**子任务评测**与**端到端文档对比评测**，严禁将 DocVQA 分数或 OmniDocBench 总分直接等同于 PDF 对比准确率。

| Benchmark / 数据集 | 发布年份与来源 | 核心评测任务 | 规模与特点 | 适用指标 | 对本系统的直接价值与局限 |
|---|---|---|---|---|---|
| **OmniDocBench** (`opendatalab/OmniDocBench`) | CVPR 2025（上海 AI Lab） | 端到端 PDF 文档解析（文本、公式、表格、阅读顺序、版面）+ *Real5-OmniDocBench*（物理退化/扫描/扭曲） | 多源真实中英文文档（财报、论文、教材、PPT、报纸等） | Text Edit Distance、Table TEDS、Formula CDM、Reading Order Edit Distance | **极高**：当前评测 Document AI（PaddleOCR-VL / PP-StructureV3 / MinerU / Docling）中英文解析最权威榜单；**局限**：评测单文档解析，不测双版本 Diff 与页面配准。 |
| **DocLayNet** (`DS4SD/DocLayNet`) | KDD 2022（IBM Research） | 页面版面分析（Layout Detection，11 类版面元素） | 80,863 页人工精细标注，覆盖财报、手册、法规、专利等 | mAP@0.5:0.95、类别 Precision/Recall | **高**：用于评测多栏、页眉页脚、表格/图/标题区域检测，指导版面分区路由与阅读顺序恢复。 |
| **PubTables-1M** (`microsoft/table-transformer`) | CVPR 2022（Microsoft） | 表格检测（TD）、表格结构识别（TSR）、表头功能分析（FA） | ~94.8 万张表格，提供规范化单元格/行列/跨行跨列标注 | **GriTS**（Top/Con/Loc）、TEDS、Acc_Con | **高**：评测复杂表格与合并单元格识别的黄金标准；**局限**：偏英文科研论文，中文金融/保单密集网格表需补充。 |
| **VisualDiff / Enron Revisions** | ICDAR 2013（Jain & Doermann） | 扫描/退化文档图像配准与视觉变更检测（增/删/改） | 基于 Enron 真实修订文档对，叠加分辨率/模糊/二值化噪声 | Patch Precision / Recall / F1、定位 IoU | **极高**：少有的面向真实**文档修订对比**基准；**局限**：年代较早、纯英文、版式较简单。 |
| **WACV 2025 Text Change Detection (TCD)** | WACV 2025（Samsung SDS） | 多语言文档图像级词粒度文本变更检测（不依赖 OCR） | 覆盖多语言与复杂字体的前后修订文档图像对，输出双向变更分割图 | Pixel/Word F1、IoU、Change Detection Recall | **高**：验证“纯视觉/免 OCR 图像特征比较”在跨字体、多语言场景下的可行性，对验证 CV 残差检测有直接参考价值。 |
| **DIBCO** (2009–2019) | ICDAR 竞赛系列 | 退化文档图像二值化与去噪预处理 | 含污渍、透字、光照不均、老旧扫描件 | F-Measure、PSNR、DRD | **中**：仅适用于评估低质量扫描件预处理去噪算法，不能用来评估业务对比。 |
| **FUNSD** | ICDAR 2019 | 扫描噪声表单理解与键值对抽取（KIE） | 199 页真实扫描表单，带词框与键值关系 | Entity F1、Relation F1 | **中**：适合评估保险投保单/表单页的键值抽取与语义关联能力。 |
| **DocVQA** | WACV 2021 | 文档图像视觉问答 | 50,000 问题 / 12,000+ 工业文档页 | ANLS（Average Normalized Levenshtein Similarity） | **中低**：仅用于评估 VLM 局部问答能力，**严禁用 DocVQA 分数代替确定性比对能力评估**。 |
| **ChartQA** | ACL 2022 | 统计图表视觉理解与数值推理 | 柱状图、折线图、饼图问答（含需底层数值读取题） | Relaxed Accuracy（±5% 数值容差） | **中高**：专门用于评估 VLM（如 Qwen2.5-VL / Gemini / GLM）在统计图表数值读取与趋势差异复核中的可靠性。 |
| **ICDAR 系列竞赛**（ICDAR 2013/2019 cTDaR、ICDAR 2023/2025） | ICDAR | 表格识别（cTDaR）、文档去扭曲（DocUNet/Dewarp）、端到端阅读理解 | 多语言真实商业与历史文档 | W-Avg F1（IoU 0.6–0.9）、TEDS、CER | **中高**：cTDaR 含真实商业/金融报表，比 PubTables-1M 更贴近中文保单/财报形态。 |

### 5.2 八层评测体系与指标适用边界

严禁混用不同层次的指标（例如用整页 SSIM 衡量关键数字召回率，或用 CER 衡量表格合并单元格结构）。

| 评测层次 | 评测目标 | 唯一适用的核心指标 | 常见误用警示 |
|---|---|---|---|
| **L1. 文档原生解析与页面画像** | PDF 打开、页面类型分类（原生/扫描/混排/乱码）、文字与图元提取 | 类型分类 Accuracy/Recall、损坏 `ToUnicode` 检出率、吞吐（pages/s） | 不能用 `charCount > 0` 替代文本可读率 |
| **L2. OCR 识别能力** | 扫描页/混排图像区字符还原 | **CER**（中文核心）、**WER**（英文）、关键数字/ID 精确匹配率 | 通用文本 CER 1% 仍可能导致保单号/金额 10% 出错，必须单列数字/ID 准确率 |
| **L3. 页面布局与阅读顺序** | 区域分割、多栏排序、页眉页脚识别 | Layout **mAP@0.5:0.95**、Reading Order **BLEU / Edit Distance** | 仅看全页无序 Bag-of-Words 会掩盖分栏错位 |
| **L4. 表格结构识别** | 行列网格、合并单元格、跨页续表 | **GriTS-Top**（拓扑）、**GriTS-Con**（内容）、**GriTS-Loc**（位置）、**TEDS** | 仅看单元格文本命中会掩盖行列错位与合并单元格错解 |
| **L5. 图像配准与几何对齐** | 扫描旋转/缩放/平移校正 | 角点重投影误差（RMSE px）、配准收敛率、配准后无变更区域 **SSIM** | 不能用“配准后全局 SSIM 高”证明没有单字数值篡改 |
| **L6. 视觉差异检测** | 图章、签名、Logo、图表、残差视觉变化 | Region-level Precision / Recall / F1、变更区域 **BBox IoU**、跨生成器零变更 **FPR** | 单像素 MAD 对抗锯齿极其敏感，不等于内容差异 |
| **L7. 语义差异识别与复核** | 等价表述过滤（如「趸交」=「一次交清」）、图表语义差异、风险定级 | Semantic Equivalence F1、**Hallucination Rate**（编造差异率）、成本/延迟 | 必须评测 VLM 把“真实数值差异误洗白为语义一致”的致命漏报率 |
| **L8. 端到端 PDF 对比准确率** | 最终用户视角的差异清单与上线结论 | **Critical Change Recall**（金额/日期/证件/保单号/条款核心变更）、Overall Diff Precision/Recall/F1、**False Positive Rate (FPR)**、**Page Alignment Accuracy**、定位 IoU@0.5、P95 延迟、峰值内存/显存 | 不能把同一处变更的 3 条重复告警当成 3 个 TP；必须做 1-to-1 空间+语义匹配去重计分 |

### 5.3 自建 `PDF-Compare-Bench` 评测基准设计方案

鉴于公开数据集几乎全部缺少“**不同平台生成的、布局漂移的真实中英文双版本 PDF 修订对**”，必须自建面向工程验证的 `PDF-Compare-Bench`（独立存放于测试集目录或内部对象存储，脱敏处理）：

1. **语料分层设计（首期 120 对文档，约 1,500–2,000 页）**：
   - **T1 原生同源数字 PDF**（20 对）：同引擎生成，包含单字数值改动、日期改动、条款增删、字体颜色/加粗变化。
   - **T2 原生跨平台生成器 PDF**（25 对，**最核心**）：相同业务数据由两套不同生成器（如 Inspire/VTS vs iText/HTML-to-PDF/Word-to-PDF）生成，包含“零实质差异（纯字体/边距/行宽/图像重压缩漂移，专测 FPR）”与“叠加精准业务改动（专测 Recall）”。
   - **T3 扫描版与退化 PDF**（20 对）：300/200/150 DPI 扫描件，叠加 1°–4° 旋转、轻微缩放、打印噪点、装订阴影。
   - **T4 图文混排与损坏字体 PDF**（15 对）：含电子水印/页眉 + 扫描正文页；以及刻意构造损坏 `ToUnicode` CMap 的“假原生”PDF。
   - **T5 复杂表格与金融报表 PDF**（20 对）：多级合并表头、跨行合并单元格、无线财务表、跨 2–4 页续表且分页边界偏移、行列重排。
   - **T6 多栏与复杂版式 PDF**（10 对）：双栏/三栏保险条款、图文绕排、竖排标题、插页/删页/拆页（1→2）/合页（2→1）/换序。
   - **T7 矢量图表、流程图与安全元素 PDF**（10 对）：矢量柱状/折线/饼图（修改单个数据柱或坐标轴刻度）、流程图节点/连线改动、二维码内容改动、印章/签名缺失或位移。
2. **Ground Truth 标注规范（每对文档一份 `ground_truth.json`）**：
   - `pageMatches`：真实页码映射关系（`1:1`、`1:2`、`2:1`、`added`、`missing`、`reordered`）。
   - `expectedDiffs[]`：每条真实差异包含 `id`、`category`（`numeric`/`text`/`table_cell`/`table_structure`/`graphic`/`chart`/`qr`/`layout`/`page_structure`）、`severity`（`critical`/`major`/`minor`）、`oldPage`、`newPage`、`oldBBoxNorm`（0..1）、`newBBoxNorm`、`oldValue`、`newValue`、`mustDetect: bool`。
   - `noiseRegions[]`：已知非实质变化（如抗锯齿、图像重压缩、等价措辞、整页统一 2mm 边距偏移），用于精确度量 **FPR**。
3. **自动评测匹配器（防刷分计分规则）**：
   - 预测差异与 GT 差异仅当满足 **页码匹配 ∧（BBox IoU ≥ 0.3 或中心点落入 GT 框扩展 10px 内）∧ 文本/类别兼容** 才记为 TP；
   - 多个预测差异命中同一个 GT 差异时，**仅计 1 个 TP，其余记为 Duplicate Penalty（重复率指标）**，彻底杜绝“多引擎重复报同一处拉高表面 Recall”的作弊效应；
   - 严守 **Critical Change Recall ≥ 99.0%**（金额/日期/保单号/姓名/证件号/现金价值核心表单元格/二维码零漏报红线）与 **跨生成器零变更文档 FPR ≤ 5%**。

---

## 6. Model & Algorithm Comparison

本节逐类评估 5 大技术路线，并对每项候选技术给出统一维度的工程判断与引入决策。

### 6.1 PDF 原生解析库对比

| 库 / 引擎 | 底层引擎 | 提取精度（文本/字体/矢量/图片） | 渲染质量与速度 | 开源协议与商用限制 | 维护活跃度 |
|---|---|---|---|---|---|
| **PyMuPDF (`pymupdf`)** | MuPDF (C) | **极高**：完整 span/font/color/flags/bbox、矢量 drawings、图片 xref 与矩阵、内置 `find_tables` | 极快（C 渲染） | **AGPL-3.0 / 商业授权**（对外网 SaaS 或闭源分发有强传染风险） | 极活跃（Artifex） |
| **PDFium (`pypdfium2`)** | Google PDFium (C++) | **中高**：文本/字符坐标准确，但 Python 绑定对矢量路径细节和表格封装弱于 PyMuPDF | **极快且渲染一致性最好**（与 Chrome 一致） | **Apache-2.0 / BSD-3-Clause**（完全商用友好） | 极活跃（Google / pypdfium2） |
| **pdfplumber** | `pdfminer.six` (纯 Python) | **高（几何与表格）**：字符级精确坐标、显式线条/矩形、可定制表格切分参数 | 无内置高速渲染，解析速度慢于 PyMuPDF 5–15× | **MIT**（商用友好） | 活跃 |
| **PDF.js (`pdfjs-dist`)** | JS/WASM | 中（浏览器端渲染 + `getTextContent` + `getOperatorList`） | 浏览器预览首选 | **Apache-2.0** | 极活跃（Mozilla） |

**原生解析关键工程结论**：
- **可精确提取的信息**：页面尺寸/旋转/CropBox、字符与 Span 级 Unicode 文本及精确 BBox、字体名/字号/粗斜体标志/RGB 颜色、显式矢量路径（线/矩形/贝塞尔曲线及其描边填充）、嵌入位图原始流与变换矩阵（CTM）、表单字段/批注/书签。
- **不同 PDF 生成器的结构差异（不可避免）**：① 同一段落可能被拆为不同粒度的 text block/span；② 伪粗体多次重叠绘制；③ 字体子集前缀随机（`ABCDEF+SimSun`）；④ 表格线可能由细长填充矩形（filled rect）而非描边线（stroke line）绘制；⑤ 老打印服务商（如 Inspire/Quadient）常出现缺失或错误的 `ToUnicode` CMap，此时**原生提取不可信，必须动态降级到 OCR**。
- **选型建议**：短期保留 `PyMuPDF` + `pdfplumber`（已在用），但通过 `PdfBackend` 抽象层隔离；将渲染与长远合规替换路径对齐到 `pypdfium2`（已在 `pyproject.toml` 可选依赖中），确保如需商业分发或对外 SaaS 时可平滑替换 AGPL 依赖。

### 6.2 OCR 与 Document AI 引擎对比

| 方案 | 架构类型 | 中文/中英混排 | 复杂版式与多栏 | 表格结构 | 扫描件适应 | 结构化输出 | CPU / GPU 速度与资源 | 本地/离线部署 | 开源协议 | 维护状态 |
|---|---|---|---|---|---|---|---|---|---|---|
| **RapidOCR (`PP-OCRv5` ONNX)** | 轻量检测+方向+识别（ONNX Runtime） | **优秀**（PP-OCRv5 较 v4 复杂场景提升约 +13pp） | 需搭配轻量版面模型（如 `PP-DocLayout` ONNX） | 需搭配 `RapidTable` / `SLANeXt` ONNX | **优秀**（配合 240–300 DPI） | 行级 Quad BBox + 文本 + 置信度 | **极快（CPU ~0.4–1.2s/页）**，RAM ~300–500MB，无 GPU 要求 | **极佳**（纯 ONNX，无 PaddlePaddle 重框架） | **Apache-2.0** | 极活跃 |
| **PaddleOCR 2.x (`PP-OCRv4`, 当前在用)** | 检测+方向+识别（PaddlePaddle CPU） | 良好 | 无 | 无 | 良好（96 DPI 下严重劣化） | 行级 BBox + 文本 + 置信度 | 偏慢（CPU ~1.5–3s/页），RAM ~1–1.5GB，包体积大，多线程不安全 | 中（依赖重，需 `libgomp1`） | **Apache-2.0** | 已被 PaddleOCR 3.x 迭代 |
| **PP-StructureV3 (PaddleOCR 3.x)** | 模块化 Document AI 管线（PP-DocLayout + PP-OCRv5 + SLANeXt + 公式） | **极佳**（OmniDocBench ~86.7） | **优秀**（多栏/阅读顺序） | **优秀**（区分 wired/wireless `SLANeXt`） | **优秀** | JSON（含版面 BBox）+ Markdown + HTML 表格 | CPU 可跑（较慢 4–10s/页）；GPU（4–6GB VRAM）~0.8–1.5s/页 | 良好（支持离线模型目录） | **Apache-2.0** | 极活跃（百度） |
| **PaddleOCR-VL (v1.5/v1.6, ~0.9B)** | 专用轻量文档解析 VLM | **SOTA**（OmniDocBench ~92.0–96.3） | **SOTA** | **SOTA** | **SOTA**（Real5-OmniDocBench 强） | Markdown / 结构化文本（注意：端到端 VLM 的词级精确 BBox 弱于检测+识别管线） | **需 GPU**（~3–6GB VRAM，vLLM/FastDeploy 加速）；纯 CPU 不可实用 | 良好（权重本地可部署，需 GPU） | **Apache-2.0** | 极活跃 |
| **MinerU 2.x / MinerU2.5** | 专用文档解析管线 / 1.2B VLM | **SOTA**（OmniDocBench ~95.7） | **极佳** | **极佳** | **优秀** | JSON（含 block bbox）+ Markdown | 管线版需 GPU（6–8GB VRAM）才流畅，CPU 极慢 | 中（模型较重） | **Modified Apache-2.0**（>100M MAU 或 >\$20M/月收入需商授；在线服务需署名） | 极活跃（OpenDataLab） |
| **Docling (IBM)** | 模块化 Document AI（DocLayNet + TableFormer + OCR插件） | 英文极佳，中文依赖挂载 RapidOCR/EasyOCR | **优秀**（DocLayNet） | **优秀**（TableFormer） | 依赖挂载 OCR | 强规范 `DoclingDocument` JSON（含完整坐标 provenance） | CPU 可用（~2–6s/页），GPU ~0.5–1.5s/页，RAM ~1.5–2.5GB | **极佳**（离线缓存 HuggingFace 权重） | **MIT**（最宽松商用协议） | 极活跃（IBM） |
| **Tesseract.js (当前前端在用)** | 传统 LSTM OCR (WASM) | **差**（中文细字、表格、印章干扰下错误率极高） | 差 | 无 | 一般 | 块/行文本 | 浏览器端 ~3–8s/页，首次需下载数十 MB traineddata | **内网离线易失败** | **Apache-2.0** | 维护稳定 |

### 6.3 Computer Vision 与图像配准/差异算法对比

不同 CV 算法解决的问题完全不同，**绝对不能把多种算法无脑堆叠**：

| 算法类别 | 具体算法 | 解决的核心问题 | 适用边界与失效场景 | 是否适合引入本系统 |
|---|---|---|---|---|
| **局部特征匹配 + 几何估计** | **ORB / AKAZE + RANSAC Affine / Homography**（轻量 CPU）；SIFT（精度更高，略慢） | **扫描件页面级配准**：解决旋转（Skew ±15°）、缩放（不同 DPI/纸张）、大位移与轻微透视变形 | 对几乎全白/少纹理页面特征点不足，此时需回退到 ECC 或页框边界对齐；**不用于直接判定内容差异** | **强烈推荐（主配准器）**：先用 AKAZE/ORB+RANSAC 估计 2D 仿射变换（Affine，6 自由度，避免 Homography 对平面扫描件过度扭曲），再用 ECC 精调亚像素对齐。 |
| **直接灰度配准** | **ECC (`cv2.findTransformECC`)** | **亚像素精细微调**（当前在用，但仅开了 `MOTION_TRANSLATION`） | 仅适合小位移（<15px）与小旋转（<3°），大偏移必不收敛 | **已使用，需升级**：改为 `MOTION_EUCLIDEAN`（平移+旋转）作为粗配准后的精调阶段，保留配准前后双指标。 |
| **感知哈希与图像特征相似度** | **pHash / dHash + 局部 SSIM + 色彩直方图** | **跨生成器嵌入图片比对**（印章、Logo、签名）与**无文本页面视觉匹配** | 对极小单字变动不敏感，不能用于密集正文页的文字比对 | **强烈推荐**：彻底替代 `graphics.py` 中的字节级 SHA-256，解决跨平台图像重压缩/重采样 100% 误报。 |
| **多尺度视觉差异与连通域定位** | **高通/形态学滤波 + 局部 SSIM Map + 形态学膨胀 + `cv2.connectedComponentsWithStats`** | **定位局部视觉差异区域（多 BBox）**并抑制字体抗锯齿微差 | 无法理解语义；必须与文本/表格/图元差异空间求差（Residual Masking）才能避免重复告警 | **强烈推荐**：替代当前 `_bbox_from_mask` 全页单一极值框与固定阈值 18。 |
| **深度视觉变更检测** | **WACV 2025 TCD / LoFTR / LightGlue** | 极端非刚性形变或多语种免 OCR 图像词级 Diff | 需 GPU、工程维护成本高、缺少成熟开箱即用工业权重 | **暂不引入**：传统特征配准 + 原生/OCR + 残差 SSIM 已能覆盖 95%+ 场景，先做实验证明确有缺口再考虑。 |

### 6.4 表格识别技术对比

| 技术方案 | 原理 | 合并单元格 | 无线/半线表 | 跨页续表 | 部署资源 | 协议 | 适用场景 |
|---|---|---|---|---|---|---|---|
| **确定性几何解析（PyMuPDF lines + pdfplumber 精细调参）** | 基于 PDF 显式矢量线 + 文本空间投影聚类 | 部分支持（有线合并可还原） | 弱（依赖文本对齐启发式） | 需上层规则拼接 | 纯 CPU，毫秒级 | AGPL / MIT | **原生 PDF 有线表首选（第一优先级）** |
| **Table Transformer (TATR, DETR-based)** | 目标检测行/列/跨行单元格（PubTables-1M 训练） | **良好** | **良好** | 需上层拼接 | CPU ~1–3s/表；GPU ~0.1s/表 | **MIT** | 学术及英文金融表成熟，中文密集框线表需微调或验证 |
| **SLANet_plus / SLANeXt (`wired` & `wireless`)** | 轻量视觉编码器 + 结构解码生成 HTML 表格 + 单元格框 | **优秀** | **优秀**（专门拆分 wired/wireless 权重） | 需上层拼接 | **RapidTable ONNX CPU ~0.3–1s/表**；GPU 毫秒级 | **Apache-2.0** | **中文扫描表/无线表/合并单元格表首选** |
| **Docling TableFormer** | Transformer 行列结构预测（支持 Fast/Accurate 两档） | **优秀** | **良好** | 需上层拼接 | CPU ~1–3s/表；GPU ~0.2s/表 | **MIT** | 若整体引入 Docling 作为 Document AI 引擎时自然复用 |

### 6.5 多模态大模型（VLM / MLLM）适用性评估

| 模型系列 | 典型代表 | 优势场景（适合交付） | 缺陷与禁用场景（严禁交付） | 本地/私有化与成本 |
|---|---|---|---|---|
| **私有化内网基座（当前在用）** | `GLM-5.3-Flash`（瑞博士场景接口） | 仅适合：高风险差异语义复核、等价措辞判定（如「趸交」vs「一次交清」）、差异根因摘要 | **严禁**：全页 PDF 替代 OCR/原生解析（当前 `newContractRecognizer.ts` 存在此滥用）；长表格逐格比对（易幻觉跳行）；无证据独立下发 `PASS` | 内网零公网数据外泄风险，受接口 `_CONTENT_LIMIT=9999` 与延迟限制 |
| **开源可本地部署 VLM** | **Qwen2.5-VL (7B/72B)** / **Qwen3-VL** | 复杂统计图表数值读取（ChartQA 强）、流程图逻辑对比、印章/手写批注语义核查、跨页语义汇总 | 72B 需多卡 GPU（~48–80GB VRAM）；7B 在密集小字长页上易遗漏单字差异 | Apache-2.0（部分大尺寸 Qwen 需确认具体版本协议），可私有化部署 |
| **公有云前沿 VLM（仅作技术对标，内网合规受限）** | **Gemini 2.5 Pro/Flash**、**GPT-4o / GPT-5**、**Claude 3.7 / 4** | 图表深度推理、复杂法律条款语义变更解释、作为离线标注辅助生成 Benchmark 候选 | 金融/保险客户敏感保单 PII **严禁外发公有云**；输出非确定性、token 成本高、大页数存在上下文注意力衰减（Lost-in-the-Middle） | API 按量计费（约 \$0.005–\$0.05/页），受企业数据安全边界禁止用于生产保单 |

**大模型使用五条铁律（防幻觉、防遗漏、控成本）**：
1. **绝不做全文主解析**：任何 VLM 在 1000+ 汉字密集合同页上的字符级漏检率都远高于 `PyMuPDF`（0%）与 `PP-OCRv5`；
2. **局部裁剪输入（Crop-First）**：只把确定性引擎或残差视觉检测定位出的**局部高风险差异切片（Old Crop + New Crop）+ 结构化原文**喂给 VLM，而非盲传整页图；
3. **结构化 JSON Schema 强校验**：输出必须包含引用的证据 ID，不合法直接降级为人工复核；
4. **单向辅助原则（Asymmetric Guardrail）**：VLM 可以“升级风险/解释差异/给出建议豁免理由”，但**严禁 VLM 单方面静默吞掉确定性引擎检出的关键数值/证件/保单号差异**（最多标记 `suggested_equivalent` 供复核人确认）；
5. **成本熔断**：单文档 VLM 调用上限（例如最多触发 ≤10 个高风险/图表局部复核请求），常规 95% 确定性页零调用。

### 6.6 候选技术引入决策总表

| 技术 / 工具 | 当前是否已使用 | 是否值得引入 | 解决什么实际问题 | 是否存在更简单替代方案 | 预期收益 | 引入成本 | 验证方式 |
|---|---|---|---|---|---|---|---|
| **PyMuPDF (`pymupdf`)** | 是（核心） | **继续保留（加抽象层）** | 原生文本、字体、矢量、图片与快速渲染 | `pypdfium2` + `pdfplumber`（合规但慢且矢量细节略弱） | 零迁移成本维持高速解析 | 低（仅封装单次打开上下文） | 单元测试 + 单页耗时基准 |
| **pdfplumber** | 是（条件触发） | **继续保留（放宽触发条件）** | 复杂有线/半线原生表格几何重建 | PyMuPDF `find_tables`（对无边框/嵌套表弱） | 通用财务/明细表表格识别率显著提升 | 极低（改触发条件与句柄复用） | T5 表格基准 GriTS / F1 |
| **PaddleOCR（`PP-OCRv4` 离线包，已确认保留并加固）** | 是（核心） | **保留并工程加固（不切 RapidOCR）** | 已随仓离线部署 `backend/vendor/paddleocr`，保留避免重新分发模型包；通过 `200 DPI` 渲染、`_OCR_LOCK` 线程锁及混排/表格回流解决精度与并发瓶颈 | `RapidOCR`（无需再切换） | 扫描/乱码/混排识别准确率与并发稳定性显著提升，零新增模型包体积 | **极低**（纯代码加固） | L2 OCR CER & 多线程批量并发回归测试 |
| **OpenCV AKAZE/ORB + Affine + ECC Euclidean + 多连通域残差** | 部分使用（仅 ECC 平移 + 单框） | **强烈建议升级** | 解决扫描倾斜/缩放配准失败、单全局框无效、字体抗锯齿误报与重复告警 | 仅调高 SSIM 阈值（会造成严重漏报） | 扫描件配准收敛率大幅提升，跨生成器视觉 FPR 降至 <5%，定位精准到局部框 | 低（纯 OpenCV 代码，零新增依赖） | L5/L6 配准误差与 T2/T3 基准 FPR/IoU |
| **感知哈希 (pHash/dHash) + 裁剪 SSIM（图片比对）** | 否（当前用 SHA-256） | **强烈建议立即引入** | 彻底消除跨平台 PDF 生成器重压缩同一 Logo/印章导致的 100% 误报 | 仅靠白名单人工豁免（运维负担重） | 跨生成器图片误报率降低 85%–95% | 极低（~50 行 OpenCV/NumPy 代码） | T2 跨生成器零变更集 FPR 测试 |
| **轻量版面分析 + 表格结构 ONNX (`PP-DocLayout` + `SLANeXt` / `RapidTable`)** | 否 | **建议阶段二引入（按需触发）** | 解决多栏阅读顺序错乱、扫描页无表格结构、无线/合并单元格表识别 | 启发式 XY-Cut 分栏（对标准双栏有效，但对复杂图文绕排弱） | 多栏文档误报大幅下降；扫描表与复杂合并表可结构化比对 | 中（增加 ~100MB 离线 ONNX 模型，CPU 可跑） | L3 阅读顺序 + L4 GriTS + T5/T6 端到端 F1 |
| **Docling (IBM, MIT)** | 否 | **备选（不急于全量引入）** | 提供开箱即用统一 Document IR、DocLayNet + TableFormer | 自建轻量 `DocumentIR` + `PP-DocLayout`/`SLANeXt` ONNX（更可控且中文更优） | 标准化程度高、MIT 商用无忧 | 中高（引入较重依赖链，中文原生支持弱于 Paddle 生态） | 阶段二作为消融对照候选在 T5/T6 实测 |
| **PaddleOCR-VL (~0.9B) / MinerU 2.5** | 否 | **仅限 GPU 服务器可选扩展，当前 CPU 环境不引入** | 复杂版式/公式/极端扫描件极限解析精度（OmniDocBench 95+） | `RapidOCR PP-OCRv5` + `PP-DocLayout` + `SLANeXt` ONNX | 极端复杂文档解析上限更高 | **高**（强依赖 GPU 显存，且 VLM 缺原生词级精确 BBox，MinerU 还有商用条款） | 仅在配备 GPU 后跑消融实验决定 |
| **内网 AI 基座 (`GLM-5.3-Flash`) / 本地 `Qwen2.5-VL`** | 是（但误用于原生页识别） | **重构用法：降级为按需局部语义复核与图表理解** | 判定语义等价表述、理解统计图表数值变更、生成可解释缺陷摘要 | 规则同义词典（覆盖固定词有效，无法覆盖自由条款与图表） | 减少语义类误报，补齐图表理解盲区，同时将 VLM 调用量砍掉 >90% | 低（调整路由与输入契约，无需新部署模型） | 实验 7 对比实验 6 的 F1/FPR 净增益与幻觉率 |
| **WACV 2025 深度文本变更检测模型** | 否 | **当前不建议引入** | 免 OCR 多语种视觉词级 Diff | 原生解析 + RapidOCR + 残差视觉检测 | 在极端生僻字体/多语种有增益，但在中文数字/金融保单场景收益边际小 | 高（无成熟生产包，需 GPU 推理与自维护） | 仅当实验 6 在生僻字体场景 Recall 不达标时再评估 |

### 6.7 外部大模型架构与算法建议逐项客观评审

针对外部大模型提出的 **「五层 PDF Visual Comparison Architecture」及「7 项算法选型建议」**，结合 `Print-Platform` 现有代码基线（单机/内网离线、默认纯 CPU、已内置 PyMuPDF/pdfplumber/OpenCV/zxing-cpp/RapidOCR 依赖、内网 `GLM-5.3-Flash` 基座、严格 BBox 证据裁剪与 Fail-Safe 要求），逐项进行客观评估并明确取舍，**绝不做无原则的观点拼接**。

#### 6.7.1 对外部五层架构设计的评审

| 外部建议模块 | 评估结论 | 合理价值（吸收点） | 缺陷与不适配点（修正/补齐方案） |
|---|---|---|---|
| **整体五层划分（Layer 1 → 2A/2B → 3 → 4 → 5）** | **采纳骨架，升级门控与中间层** | 五层心智模型非常清晰，把 **2A 原生提取** 与 **2B 视觉解析** 明确拆为异构双轨，直击“不依赖单一 OCR/VLM”的核心原则，便于研发与业务对齐。 | 外部图示存在 **4 个结构性缺口**：① Layer 1→2A/2B 缺少**动态路由闸门**（若静态并行全跑 2A+2B，将违背“确定性优先”并引发巨大算力浪费）；② Layer 2A/2B 缺少**统一文档中间表示（Canonical Document IR）**，异构输出无法进入统一对齐；③ Layer 4→5 缺少**跨引擎融合与残差屏蔽层**（会复现当前 `engine.py` 线性拼接导致的重复告警风暴）；④ 缺少**覆盖率与 Fail-Safe 硬门控**（未解析页不可静默判一致）。 |
| **Layer 1 — Document Ingestion**（旧/新 PDF、扫描件、图文混排） | **采纳并强化** | 明确把扫描件与图文混排纳入入口视角。 | 仅列输入类型不够；需在 Layer 1 内嵌**单次打开会话（`DocumentSession`）**与**7 项确定性页面画像（含 `ToUnicode` 乱码率与未覆盖图像占比）**，真正驱动按页动态路由。 |
| **Layer 2A — Native Extraction** & **Layer 2B — Visual Parsing** | **吸收双轨理念，驳回 2B 三框架堆砌** | 原生与视觉双轨边界清晰。 | 外部建议在 Layer 2B 同时列举 `PaddleOCR-VL`、`MinerU`、`Docling` 属于典型“热门框架并列罗列”，三者能力高度重叠且前两者强依赖 GPU。本项目坚持**按硬件档位单选**：CPU 离线默认用随仓部署的加固版 `PaddleOCR (200 DPI + _OCR_LOCK)` + 原生/OCR 表格重建；仅 GPU 档位可选 `PP-StructureV3` 或 `PaddleOCR-VL`。 |
| **Layer 3 — Document Alignment**（页面匹配、区域匹配、坐标配准、**内容锚点**） | **高度认可并重点吸收** | **「内容锚点（Content Anchors）」**是极有价值的补充！当打印服务商与打印平台因段落增删、字体宽窄不同导致下半页整体顺延 80pt 时，全局 Affine/ECC 配准会失效，必须依靠标题、表头、字段标签、固定印章等强确定性锚点做**分段区域对齐**。 | 外部建议未说明对齐层次关系。需固化为**三级递进对齐**：① 多模态页级匹配（文本+视觉 pHash，含 1:2/2:1 拆合页流式比对）；② 内容锚点分段区域对齐；③ 几何配准（Affine + ECC，且必须保留配准前/后双指标，绝不隐藏版式偏移）。 |
| **Layer 4 — Multi-dimensional Difference Detection** | **部分采纳并补齐遗漏维度** | 明确区分 Text / Visual / Layout / Table / Image 五类差异。 | **遗漏了本项目已存在且关键的两维**：**Vector Graphics Diff（矢量图形/流程图/统计图）** 与 **Barcode / QR Diff（`zxing-cpp` 二维码/条码核验）**；且 Visual Diff 必须明确为**残差视觉差（Residual Visual Diff）**而非与文本/表格重复告警的裸像素差。 |
| **Layer 5 — Comparison & Verification**（定位、分类、置信度、人工复核、报告） | **重构为融合、复核与 Fail-Safe 层** | 保留了人工复核闭环、置信度与报告生成，契合本项目既有工作台定位。 | 命名与 Layer 4 存在语义重叠（Comparison 已在 Layer 4 完成）；更重要的是缺少**证据与语义分离机制**（VLM 输出须经证据回查且不可静默洗白关键数值差异）与 **Fail-Safe 覆盖率门禁**。 |

#### 6.7.2 对外部 7 项推荐算法的逐项评估与替代方案

| 技术方向 | 外部推荐技术 | 评估结论 | 不照搬/调整的客观依据（结合本项目基线） | 本项目最终选型与替代方案 |
|---|---|---|---|---|
| **1. PDF 原生解析** | `PyMuPDF`、`PDFium` | **部分采纳（主备抽象 + 补 `pdfplumber`）** | 运行时同时跑两套库属于纯冗余；`PyMuPDF` 有 AGPL-3.0 协议风险，`pypdfium2` 已在本项目 `pyproject.toml` 预留但未接入；同时对方遗漏了本项目已在用的 `pdfplumber`（MIT，有线表几何解析强）。 | 封装 `PdfBackend` 抽象层：短期 `PyMuPDF`（原生提取）+ `pdfplumber`（复杂有线表）；长期保留 `pypdfium2`（Apache-2.0）作为高一致性渲染及对外商业化去 AGPL 替换通道。 |
| **2. OCR** | `PaddleOCR-VL`、`MinerU` | **不采纳为默认引擎（保留加固版 `PaddleOCR`）** | ① 本项目默认单机/内网 **纯 CPU、4核/4GB RAM** 部署，0.9B–1.2B VLM 在 CPU 上完全无法满足 20–50 页保单时延；② 端到端 VLM 输出偏 Markdown，缺乏稳定词级精确 BBox，不利于红框高亮与 `.data/evidence/` 精准裁剪；③ `MinerU` 存在 Modified Apache-2.0 商用阈值与在线署名约束；④ 仓内已随附离线 `PaddleOCR` 模型目录。 | **默认 CPU 离线档**：**保留 `PaddleOCR`（`backend/vendor/paddleocr`）**，通过 `200+ DPI` 渲染、`_OCR_LOCK` 推理线程锁、乱码/混排局部触发及 OCR 表格回流加固（不切 `RapidOCR`）。<br>**可选 GPU 档**：仅在配备 GPU 且消融实验达标时按需扩展 `PP-StructureV3` 或 `PaddleOCR-VL`（Apache-2.0）。 |
| **3. 图像配准** | `SIFT`、`ORB`、`ECC` | **吸收思路，精简为级联策略** | `SIFT` 与 `ORB` 功能重叠，无须并列运行；`ORB` 在黑白文字页角点易聚集且尺度鲁棒性弱，直接用 Homography 易在局部误匹配时导致整页透视扭曲；当前 `visual.py` 仅做 `ECC (MOTION_TRANSLATION)` 无法应对旋转与缩放。 | **两阶段确定性级联**：Stage 1 用 **`AKAZE`（或快速 `ORB`）+ RANSAC 2D Affine（6 自由度）** 解决旋转/缩放/大位移（特征点不足时回退 `SIFT`）；Stage 2 用 **`ECC (MOTION_EUCLIDEAN)`** 亚像素精调；同步输出配准前/后指标，绝不掩盖版式偏移。 |
| **4. 图像比较** | `SSIM`、差分图、`局部特征` | **采纳并工程化落地** | 外部建议方向正确但颗粒度偏粗；本项目真实痛点是跨平台生成器重压缩导致 `graphics.py` SHA-256 100% 误报，以及 `visual.py` 单一全局框+抗锯齿误报。 | 拆分为两层：① **嵌入图片**：`pHash/dHash + 局部特征/配准后局部 SSIM` 彻底替代 SHA-256；② **整页视觉**：`局部滑窗 SSIM Map + 形态学抗锯齿过滤 + 多连通域分割 + Residual Visual Masking`（屏蔽已被文本/表格/图元解释的区域）。 |
| **5. 布局检测** | `DocLayNet 训练体系`、`Layout 模型` | **分阶段采纳（先规则后轻量中文模型）** | 准确命中当前 `extract.py:144` 纯 `(y,x)` 排序在多栏失效的痛点；但 `DocLayNet` 是英文为主的数据集/标签体系，直接硬套未验证的英文权重在中文保险单据上易产生域偏移。 | **P1（零模型成本）**：先落地确定性 `XY-Cut` + 投影谷值分栏覆盖标准双栏原生页；<br>**P2（按需 ONNX）**：在复杂多栏/图文绕排页按需触发 **`PP-DocLayout` ONNX**（对中英文商业文档更友好），并以 `DocLayNet` 11 类体系作为自建标注规范参考。 |
| **6. 表格识别** | `PaddleOCR-VL`、`Table Transformer` | **吸收“专用结构模型”思路，替换具体选型** | `Table Transformer (TATR)` 基于英文论文 `PubTables-1M`，对中文高密度细框线财务/保单表存在域偏移且 CPU 较慢；`PaddleOCR-VL` 强依赖 GPU；且外部方案忽略了原生表确定性解析优先与**跨页续表拼接**。 | **分层表格引擎**：① 原生有线表优先确定性 **`PyMuPDF lines + pdfplumber`**（放宽当前仅认保单年度的硬限制）；② 扫描表/无线表/合并单元格按需调用 **`RapidTable + SLANeXt (wired/wireless ONNX)`**（Apache-2.0，中英文强且 CPU 可跑）；③ 补齐**跨页续表拼接**与无主键表相似度行对齐。 |
| **7. 视觉理解** | `Qwen3-VL` | **采纳定位（仅做复杂图形与语义），不锁定单一模型** | 将 VLM 精准限定在“复杂图形与语义判断”而非主解析，非常合理；但直接绑定 `Qwen3-VL` 脱离了 `Print-Platform` 当前无 GPU、仅通过内网 AI 基座调用 `GLM-5.3-Flash` 的现实运行约束。 | 抽象为 **`SemanticVerifier` 接口**，严格遵循**局部裁剪输入 + JSON Schema 校验 + 原始证据回查 + 单向不洗白护栏**：当前默认对接现有内网 AI 基座（`GLM-5.3-Flash`），未来具备 GPU 或内网基座上线 `Qwen3-VL` / `Qwen2.5-VL` 时无缝切换。 |

---

## 7. Target Architecture

### 7.1 融合收敛后的「路由门控五层架构」

综合第 2–4 节源码审计事实与第 6.7 节外部建议评审结论，最终目标架构吸收外部方案清晰的**五层分层心智模型**，同时补齐其缺失的**单次摄取缓存、页面动态路由门控、统一 Canonical IR、内容锚点分段对齐、矢量/二维码双维、跨引擎残差融合与 Fail-Safe 裁决门禁**。

结合 `Print-Platform` 单体 FastAPI + 本地/离线部署的实际规模，**不拆分为过度复杂的微服务**，而是在 `backend/app/services/pdf_compare/` 内按以下五层构建高内聚、可插拔的流水线，同时彻底退役前端重复的业务结论对比逻辑（浏览器专注预览、交互高亮、坐标标注与人工复核）。

```mermaid
flowchart TD
    subgraph L1["Layer 1 — Document Ingestion & Intelligent Routing Gate"]
        SESS["DocumentSession (单次打开句柄 + 150DPI/250DPI 分级渲染缓存)"]
        PROF["Page Profiler (7项画像: 字符数/ToUnicode可读率/未覆盖图占比/分栏/表格/矢量密度)"]
        RTR{"Per-Page Dynamic Router (确定性优先, 禁止静态盲跑2B)"}
    end

    subgraph L2["Layer 2 — Heterogeneous Dual-Track Parsing -> Canonical IR"]
        L2A["Layer 2A: Native Extraction (PyMuPDF/PDFium抽象 + 伪粗体去重 + pdfplumber有线表 + XY-Cut)"]
        L2B["Layer 2B: Conditional Visual & DocAI Parsing (仅扫描/乱码/混排ROI/复杂表触发: 加固版PaddleOCR @200+DPI + PP-DocLayout/SLANeXt + zxing-cpp)"]
        IR["Canonical Document IR (统一[0,1]去旋转归一化坐标 + Text/TableGrid/Image/Vector/QR + Provenance & Quality)"]
    end

    subgraph L3["Layer 3 — Three-Level Document Alignment"]
        A1["3.1 多模态页级匹配 (文本SimHash/TF-IDF + 视觉pHash + 1:2/2:1拆合流式对齐)"]
        A2["3.2 内容锚点分段对齐 (标题/表头/字段标签/印章锚点 -> 解决段落增删导致的非刚性纵向顺延)"]
        A3["3.3 几何图像配准 (AKAZE/ORB Affine + ECC Euclidean, 保留配准前后双指标)"]
    end

    subgraph L4["Layer 4 — 7-Dimensional Deterministic Difference Detection"]
        C_TXT["Text & Style Diff (阅读顺序/Token/数值/颜色/字号)"]
        C_TBL["Table Diff (主键/相似度行对齐 + 合并单元格 + 跨页续表)"]
        C_LAY["Layout Diff (局部偏移/截断重叠/整页边距聚合)"]
        C_IMG["Image Diff (pHash + 局部特征/局部SSIM)"]
        C_VEC["Vector & Chart Diff (去表格线 + 区域聚类)"]
        C_QR["Barcode / QR Diff (zxing-cpp @250DPI)"]
        C_VIS["Residual Visual Diff (局部SSIM Map + 多连通域)"]
    end

    subgraph L5["Layer 5 — Fusion, Semantic Verification, Fail-Safe & Reporting"]
        FUS["Evidence-Driven Fusion (权威层级去重 + Residual Visual Masking + 冲突消解)"]
        SEM["Optional Tier-3 SemanticVerifier (仅3%-8%局部高风险/图表切片 -> 内网AI基座/未来Qwen3-VL + 证据回查)"]
        SAFE["Coverage Gate, Ignore Rules & Fail-Safe Verdict Engine (覆盖不足强制无法判定)"]
        OUT["Structured Report, .data/evidence 裁剪固化 & Interactive Review UI"]
    end

    SESS --> PROF --> RTR
    RTR -->|"Route A: 原生数字页"| L2A
    RTR -->|"Route B/C: 扫描/乱码页"| L2B
    RTR -->|"Route D: 图文混排页"| L2A
    RTR -->|"Route D: 未覆盖图像ROI"| L2B
    L2A --> IR
    L2B --> IR
    IR --> A1 --> A2 --> A3
    A3 --> C_TXT
    A3 --> C_TBL
    A3 --> C_LAY
    A3 --> C_IMG
    A3 --> C_VEC
    A3 --> C_QR
    A3 --> C_VIS
    C_TXT --> FUS
    C_TBL --> FUS
    C_LAY --> FUS
    C_IMG --> FUS
    C_VEC --> FUS
    C_QR --> FUS
    C_VIS --> FUS
    FUS --> SEM --> SAFE --> OUT
```

### 7.2 核心模块职责与收口方案

1. **Layer 1：统一 `DocumentSession` 与页面画像路由（解决 8 次重复打开与盲目调模型）**：
   - 一次对比任务仅打开 `old.pdf` 和 `new.pdf` 各一次（上下文管理器托管生命周期），内部维护按 `(page_no, dpi)` 键控的 LRU 渲染缓存（例如视觉与热力图共用 150 DPI，OCR 与 QR 共用 250 DPI），全流程解析耗时与内存峰值大幅下降。
   - 页面画像器先于 Layer 2B 运行，精准拦截清晰原生页，杜绝外部图示中“2A/2B 无条件静态并行”带来的算力浪费。
2. **Layer 2：统一 `Canonical Document IR`（消除跨引擎、跨生成器语义割裂）**：
   - 所有坐标在进入 Layer 3 前统一归一化至标准阅读坐标系 `[0.0, 1.0]`（自动消除页面旋转 `rotation` 与 A4/Letter 尺寸差异），同时保留原始 PDF `pt` 坐标用于精准渲染与裁剪；
   - 每个文本单元（`TextBlock` / `TextLine` / `Span`）、表格（`TableGrid`，显式记录 `row_span`/`col_span` 与 `cell_bbox`）、图片（`ImageObject`，记录 `pHash` + 像素裁剪句柄）、矢量组（`VectorGroup`）、二维码（`QrObject`）均附带 `provenance`（来源引擎：`native` / `ocr` / `table_ai`）与 `quality_score`。
3. **Engine Abstraction（统一可插拔引擎契约）**：
   ```python
   class PdfBackend(Protocol):
       def open(self, data: bytes) -> DocumentHandle: ...
       def extract_native_page(self, handle: DocumentHandle, page_no: int) -> NativePageRaw: ...
       def render_page(self, handle: DocumentHandle, page_no: int, dpi: int) -> np.ndarray: ...

   class OcrEngine(Protocol):
       name: str
       def recognize(self, image_bgr: np.ndarray, roi: BBoxPx | None = None) -> list[OcrSpan]: ...

   class LayoutEngine(Protocol):
       name: str
       def analyze(self, image_bgr: np.ndarray, native_blocks: list[TextBlock]) -> LayoutResult: ...

   class TableEngine(Protocol):
       name: str
       def extract_tables(self, page: PageContext) -> list[TableGrid]: ...

   class SemanticVerifier(Protocol):
       name: str
       def verify_diff(self, diff: CandidateDiff, old_crop: bytes, new_crop: bytes) -> SemanticNote: ...
   ```
   - 所有 OCR/Layout/Table 引擎内部必须实现**线程安全池化或推理锁**，适配 `batch_runner.py` 的 `ThreadPoolExecutor`。
4. **废除危险的批量快比双轨制（统一全量与批量引擎）**：
   - 移除 `_FAST_COMPARE_PAGE_THRESHOLD = 16` 的“一刀切降级”逻辑；
   - 改为**性能分级策略（Speed Profile）**：批量模式默认跳过昂贵的“整页高分辨率热力图落盘”，仅对**有差异页或低相似度页**按需生成热力图与局部截图；原生页走高速确定性路径（实测 PyMuPDF 文本+表格提取 ~10–30ms/页，45 页保单全量确定性比对可在 **2–4 秒内完成**），绝不跳过扫描页 OCR、表格结构、二维码或图像覆盖门控！
5. **前后端职责彻底解耦**：
   - `POST /api/v1/pdf-compare/tasks`（升级为支持同步小文件 + 异步任务轮询/SSE 大文件）成为**唯一权威差异源**；
   - 批量 `checksSnapshot`（15 核心字段抽检）直接复用 `DocumentIR`（含 OCR 补全后的文本与表格），不再重复打开 PDF；
   - 前端卸载 `comparePageElements` 的独立结论计数与强制 `model_scene` 整页识别，仅保留浏览、缩放、热力图叠层、人工复核与白名单操作。

### 7.3 Layer 3 深化设计：内容锚点分段对齐机制（Content Anchor Piecewise Alignment）

吸收外部方案在 Layer 3 提出的「内容锚点」思想，针对**“跨平台生成器或版本修订引起局部段落增删/行距变化，导致下半页整体顺延而全局 Affine/ECC 配准失效”**的典型文档痛点，设计三级对齐中的核心中间环节——**内容锚点分段对齐**：

1. **高确定性锚点抽取（Anchor Extraction）**：在已配对页面的 `Canonical IR` 中提取稳定地标作为锚点：
   - **结构锚点**：章节标题（如 `一、保险责任`、`1.2 合同成立`）、表格表头行、分栏分割线；
   - **业务标签锚点**：高区分度字段标签（如 `保险合同编号：`、`投保人信息`、`被保险人信息`、`特别约定`）；
   - **视觉锚点**：高相似度嵌入 Logo、固定签章框、解码内容一致的二维码。
2. **单调锚点匹配与分带切分（Monotonic Band Partitioning）**：
   - 通过最长递增子序列 / 单调动态规划配对新旧页上的同名锚点，将整页沿阅读主轴（通常为 Y 轴，多栏则按栏内 Y 轴）切分为若干个对齐的子区间（`Band_1, Band_2, ..., Band_k`）。
3. **分带局部对比与坐标补偿（Per-Band Comparison）**：
   - 每个 `Band` 内部独立计算局部垂直偏移 $\Delta y_k$，从而将“上半页多出 2 行导致的下半页所有元素统一顺延 30pt”精准收敛为**上部新增文本差异 + 1 条局部版式顺延说明**，而不会触发下半页 40 个文本块、5 个矢量框、2 张图片的连锁位置误报与视觉红框爆炸！
   - 图像视觉比对亦可在锚点偏移较大时按 `Band` 分段配准后再计算残差 SSIM，大幅降低跨平台重排文档的视觉 FPR。

---

## 8. Multi-engine Collaboration Strategy

多引擎架构最忌讳两件事：**“把每个引擎的结果直接 append 在一起（当前系统的问题）”**，以及**“简单按引擎数量多数投票（忽略错误相关性）”**。

### 8.1 引擎错误相关性与权威层级（Authority Hierarchy）

不同引擎的错误模式高度不对称且存在相关性，不能等价投票：
- **Native PDF vs OCR**：当 `ToUnicode` 正常（可读率 ≥ 0.90）时，Native 字符错误率 ≈ 0%，OCR 字符错误率 0.5%–3%，此时 OCR 与 Native 冲突**绝对以 Native 为准**；反之当 `ToUnicode` 损坏或页面为扫描件时，Native 不可用，权威移交至 OCR。
- **OCR vs Pixel/SSIM**：二者同受图像模糊/低对比度影响（存在正相关错误），不能用“OCR 没识出变化 + SSIM 略低”简单投票抵消，而应标记 `needsReview`。
- **Table Engine vs Text Diff**：同一物理区域的文字只能归属一个主比较器；表格结构成功识别且双侧对齐后，单元格内容由 `TableComparator` 独占裁决，防止在 `TextComparator` 重复报出。
- **VLM vs Deterministic Engines**：VLM 存在幻觉与数值遗漏风险，永远处于**非否决辅助层（Advisory Layer）**。

```
区域权威优先级（按内容类型）：
1. 正常原生文本区：Native Text > Table Structure (表格内) > OCR (仅补充图像内嵌字) > Residual Visual
2. 扫描/损坏字体页：Table AI / 加固版 PaddleOCR (200 DPI + 表格回流) > Residual Visual
3. 条码/二维码区：zxing-cpp 解码值 > 像素视觉
4. 嵌入图片/印章/签名：pHash + 配准后局部 SSIM > 原始字节 SHA-256（彻底淘汰字节哈希）
5. 统计图表/流程图：矢量/原生标签提取 + 残差视觉检测定位变更 → 触发 VLM 局部语义解释
```

### 8.2 四阶段结果融合机制（Evidence-Driven Fusion）

1. **阶段一：同域归一与空间索引（Spatial Indexing）**  
   所有比较器产出的候选差异 `CandidateDiff` 均写入页级归一化坐标索引（R-tree 或简单二维网格，单页通常 <200 框），标注 `domain`（`text`/`table`/`qr`/`image`/`vector`/`visual`）与 `bbox_norm`。
2. **阶段二：跨引擎归因去重（Attribution & Residual Suppression）**
   - **表格-文本防分裂**：若一侧识别出表格而另一侧失败（单侧表退化），融合器自动将单侧表格区域内的原始文本与对侧对应区域文本做降级比对，**不直接抛出整张 `missing_table` + 50 条 `delete` 文本的爆炸告警**，而是输出 1 条 `table_structure_degraded` + 真实内容差异。
   - **表格线-矢量去重**：落在已识别表格 `bbox` 内部的水平/垂直矢量线段自动归属表格域，不再由 `VectorComparator` 重复上报。
   - **视觉残差掩码（Residual Visual Masking，最关键去重）**：在生成视觉差异连通域前，先将所有已被 `Text`、`Table`、`QR`、`Image` 检出差异的 BBox（适当外扩 4–6px）在像素差 Mask 上**标记为已解释（Explained）**，将其关联为对应内容差异的 `visualEvidence`（增强置信度！）；只有**剩余未被任何结构化比较器解释的连通域**，才独立生成 `residual_visual_diff`（专门捕获手写批注、印章残缺、遮挡、重叠打印、渲染乱码等结构化引擎盲区！）。
3. **阶段三：冲突消解矩阵（Conflict Resolution Matrix）**

| 引擎组合冲突情形 | 根因诊断 | 融合裁决策略 |
|---|---|---|
| `Text/Table Diff = 无差异`，但 `Residual Visual Diff = 显著差异` | 可能是字体渲染异常、文字重叠/截断、印章/背景/图表改动、或扫描漏识 | **保留视觉差异**（不吞掉！），标为 `visual_anomaly` (`needsReview=True`)；若落在图表/印章区，可选触发 VLM 局部解释 |
| `Native Text = 有差异`，但 `Visual SSIM ≈ 1.0` | 可能是不可见/白色隐藏文本层、重叠伪粗体层差异、或极微小单字改动（如 `1`→`7`） | 检查局部裁剪像素差：若局部裁剪像素确实不同 → **确认为高风险真实文本差异**；若局部像素完全一致（如隐藏 OCR 底层不同）→ 降级为 `technical` (`hidden_text_layer_diff`) |
| `Image SHA-256 不同`，但 `pHash 汉明距离 ≤ 4` 且 `配准后局部 SSIM ≥ 0.96` | 跨平台 PDF 生成器重编码/重压缩/微调分辨率 | **静默判定为图像无实质变化**（记入 debug trace，不报 `high` 差异） |
| `确定性引擎 = 关键数值差异`，但 `VLM = 语义一致` | VLM 幻觉或误容忍 | **确定性证据胜出**，维持 `high`/`FAIL`，仅附注 VLM 意见并保留人工复核入口 |
| `确定性引擎 = 文本措辞差异`（非关键数值），且 `VLM = 语义等价`（带理由） | 如「趸交」vs「一次交清」、「保至终身」vs「被保险人终身」 | 不静默删除，降级为 `semantic_equivalent`（`low` 风险，`needsReview=False` 或可配置自动折叠） |

4. **阶段四：差异聚合（Diff Clustering）**  
   对整页统一偏移（如所有文本块 `dx ≈ +12pt, dy ≈ -8pt`，方差 < 2pt）自动聚合为 **1 条页级 `global_margin_shift` 版式差异**，彻底消除“页边距微调 3mm 爆出 150 条 `layout` 差异”的噪声风暴。

---

## 9. Intelligent Routing Strategy

不同 PDF 页面特征差异巨大，**绝对不能让所有页面走同一条 OCR 或 VLM 管道**。新架构在**单页粒度（Per-Page）**而非仅在整文档粒度进行动态路由（因为真实保单常出现：第 1–2 页封面图片、第 3–6 页原生表格+签章混排、第 7–30 页双栏原生条款、第 31 页扫描回执）。

### 9.1 页面特征画像指标（Page Profiling Features）

在 `Native PDF Extraction` 完成后（耗时 <5ms/页），对每一页计算 7 个轻量确定性画像指标：
1. `native_char_count`：过滤控制符与重复水印后的有效字符数。
2. `readable_char_ratio`：合法中英文、数字与常用标点占比（复用前端 `pageElements.ts:46-65` 已验证的 `ToUnicode` 乱码检测逻辑，阈值 `< 0.70` 视为字体映射异常）。
3. `image_area_ratio`：嵌入位图（剔除纯白/纯色背景装饰）占页面面积比例。
4. `uncovered_image_ratio`：嵌入位图区域中**未被原生文本覆盖**的面积比例（用于精准识别“电子页眉 + 扫描主体”的混排页）。
5. `drawing_density`：非表格线矢量路径密度与闭合几何聚类数（用于识别流程图、矢量图表）。
6. `column_score`：文本块水平投影谷值分析（快速识别双栏/多栏排版）。
7. `table_signal`：正交线段交点数 + 文本列对齐熵（摆脱当前仅看“保单年度+金额”的过拟合判断）。

### 9.2 动态路由决策树

```mermaid
flowchart TD
    P["单页 Native 预提取 + 7项画像特征"] --> C1{"readable_char_ratio < 0.70\n且 native_char_count >= 20?"}
    C1 -->|"是 (损坏ToUnicode/乱码页)"| R_BROKEN["Route B: 废弃原生文本 -> 200DPI 渲染 -> 加固版 PaddleOCR + OCR表格回流"]
    C1 -->|"否"| C2{"native_char_count < 30\n且 image_area_ratio > 0.25?"}
    C2 -->|"是 (纯扫描/图片页)"| R_SCAN["Route C: 200DPI 渲染 -> 倾斜校正 -> 加固版 PaddleOCR + zxing-cpp"]
    C2 -->|"否"| C3{"uncovered_image_ratio > 0.30\n(如电子页眉+扫描正文/大图)?"}
    C3 -->|"是 (图文混排页)"| R_HYB["Route D: 原生层保留 + 仅对未覆盖图像ROI区域做200DPI局部OCR + zxing"]
    C3 -->|"否 (标准原生数字页)"| R_NAT["Route A: 原生主干 (零OCR) -> 若多栏启XY-Cut排序 -> 若像表格启PyMuPDF+pdfplumber"]

    R_NAT --> C4{"存在嵌入图/二维码候选?"}
    C4 -->|"是"| QR_IMG["嵌入图pHash/SSIM + 局部ROI zxing解码"]
    C4 -->|"否"| VIS_GATE

    R_BROKEN --> VIS_GATE
    R_SCAN --> VIS_GATE
    R_HYB --> VIS_GATE
    QR_IMG --> VIS_GATE

    VIS_GATE{"整页150DPI配准(Affine+ECC) + 残差视觉检测"} --> C5{"存在未解释残差图表区\n或高风险非数值语义冲突?"}
    C5 -->|"是 (仅约3%-8%页面)"| VLM["Route E: 裁剪Old/New局部图 + 证据 -> Tier-3 VLM语义/图表复核"]
    C5 -->|"否 (92%-97%页面)"| DONE["直接进入融合与Fail-Safe裁决 (零VLM调用)"]
    VLM --> DONE
```

### 9.3 关键路由修正（直接修复当前代码反模式）

- **彻底废除前端强制 VLM 路由**：将 `src/config/newContractRecognizer.ts` 中硬编码的 `'model_scene'` 改为默认 `'auto'`（后端路由驱动），原生清晰文本页零调用 AI 基座，仅在扫描失败、图表解释、高风险语义复核时触发。
- **按页而非按整文件决定快速/全量策略**：彻底删除 `batch_verify.py:24` 的 `_FAST_COMPARE_PAGE_THRESHOLD = 16` 一刀切降级。原生纯条款页（Route A）本身只需 ~15ms/页，40 页合同仅 ~0.6 秒；只有真正触发 OCR 或高分辨热力图的复杂页才消耗额外算力，且可由任务级 `profile` 控制是否持久化 PNG 热力图。
- **跨页拆合页（`split_candidate` / `merge_candidate`）不再直接放弃**：对 `1↔2` 或 `2↔1` 候选页，先做流式拼接文本 Diff（按阅读顺序跨页合并文本流），确认是否存在真实业务内容增删，再同时保留 `page_structure (pagination_shift)` 提示，避免分页漂移掩盖核心数值篡改。

---

## 10. Difference Evidence & Confidence Design

### 10.1 证据驱动的规范化差异数据契约（`DiffItem v2`）

严格遵循**“原始证据与模型语义解释物理分离”**原则，每条差异遵循统一 Schema：

```json
{
  "id": "DIFF-0001",
  "category": "numeric | business_content | text | table_cell | table_structure | graphic | chart | qr | layout | page_structure | technical | visual_anomaly | undetermined",
  "severity": "critical | major | minor | info",
  "source": {
    "document": "old.pdf",
    "page": 3,
    "bboxNorm": {"x": 0.612, "y": 0.421, "w": 0.145, "h": 0.024},
    "bboxPdf": {"x0": 364.1, "y0": 354.5, "x1": 450.4, "y1": 374.7},
    "rawContent": "74,804.00",
    "normalizedContent": "74804",
    "provenance": "native_pymupdf"
  },
  "target": {
    "document": "new.pdf",
    "page": 3,
    "bboxNorm": {"x": 0.614, "y": 0.425, "w": 0.145, "h": 0.024},
    "bboxPdf": {"x0": 365.3, "y0": 357.8, "x1": 451.6, "y1": 378.0},
    "rawContent": "80,000.00",
    "normalizedContent": "80000",
    "provenance": "native_pymupdf"
  },
  "detection": {
    "primaryMethod": "table_cell_diff",
    "corroboratingMethods": ["residual_visual_pixel_delta"],
    "evidenceRef": {
      "oldCrop": ".data/evidence/VR-20261125-A1B2/diff_DIFF-0001_old.webp",
      "newCrop": ".data/evidence/VR-20261125-A1B2/diff_DIFF-0001_new.webp",
      "heatmap": "p3-3-after.png",
      "tableContext": {"tableId": "T1", "rowKey": "year:1", "column": "现金价值"}
    }
  },
  "confidence": {
    "score": 0.98,
    "calibrationBucket": "high",
    "factors": {
      "extractionQuality": 1.0,
      "alignmentQuality": 0.99,
      "visualCorroboration": 1.0
    }
  },
  "semanticOverlay": null,
  "needsReview": true,
  "exemption": null
}
```

- **`semanticOverlay` 独立子对象**（仅在触发 Tier-3 VLM 时填充，绝不覆写 `source`/`target`/`detection`）：
  ```json
  {
    "model": "GLM-5.3-Flash",
    "scene": "audit",
    "judgment": "substantive_diff | equivalent_phrasing | chart_value_diff | uncertain",
    "explanation": "第1保单年度现金价值由 74,804.00 变更为 80,000.00，属于核心给付数值差异。",
    "groundedEvidenceVerified": true
  }
  ```
- 若 `semanticOverlay` 引用的数值/原文在 `source.rawContent` / `target.rawContent` 中找不到对应字符串，强校验器自动将其置为 `groundedEvidenceVerified: false` 并丢弃其自动降级建议，防止模型幻觉污染报告。

### 10.2 可解释置信度计算模型（替代当前硬编码魔数）

废弃当前 `text_diff.py`/`tables.py`/`visual.py` 中写死的 `0.78–0.93`，改为**三因子可分解置信度**：

$$\text{Confidence} = w_1 \cdot Q_{\text{extract}} + w_2 \cdot Q_{\text{align}} + w_3 \cdot Q_{\text{corrob}}$$

- $Q_{\text{extract}}$（提取质量，权重 0.45）：原生可读文本为 `1.0`；OCR 文本取涉及 span 的最低/加权识别得分（如 `min(ocr_scores)`）；表格取表结构对齐完整度。
- $Q_{\text{align}}$（对齐质量，权重 0.30）：页面配对置信度 × 区域/行对齐匹配度（或图像配准内点率 Inlier Ratio）。
- $Q_{\text{corrob}}$（交叉佐证，权重 0.25）：结构化内容差异在配准后对应 BBox 区域内是否存在显著局部像素变化（有佐证 `1.0`，纯隐藏层文本变化 `0.4`）。

并在 `PDF-Compare-Bench` 验证集上执行 **Temperature Scaling / Reliability Diagram 校准**，确保标称 `0.90` 的置信度对应真实的 ~90% 精确率。

### 10.3 强制 Fail-Safe 契约（零静默漏报底线）

所有入口（手工 `/api/v1/pdf-compare/tasks` 与批量 `batch_verify.py` 共享同一裁决器）必须满足以下不可绕过的不变量：

1. **禁止未解析页参与「一致」裁决**：任何一页出现 PDF 解析异常、乱码且 OCR 不可用、OCR 推理失败、图像渲染失败或配准彻底发散，页面覆盖状态强制为 `failed` 或 `incomplete`，整份任务结论强制为 **`无法判定`**（绝不允许返回 `一致`）。
2. **禁止空覆盖假通过**：修复 `batch_verify.py` 的快比缺陷——任何未检查 `imageCount`/`drawingCount` 或未执行 OCR 覆盖确认的页面，绝不允许标记为 `one_to_one (confident=True)` 空白页。
3. **禁止 VLM 静默洗白**：`critical` 级别确定性差异（金额、日期、保单号、证件号、姓名、二维码、表单元格数值）即使 VLM 返回 `PASS`/`CONSISTENT`，机器最终结论仍锁定为 **`存在异常 / FAIL`**，仅在报告中并列展示 AI 备注供人工复核。
4. **原始页面留证**：对所有 `无法判定` 或 `需复核` 页面，保留原始高保真页面图像（或可追溯路径）与失败原因码（`BROKEN_TOUNICODE_NO_OCR`、`REGISTRATION_DIVERGED`、`SPLIT_PAGE_REVIEW` 等），确保人工复核一键直达现场。

---

## 11. Benchmark & Experimental Plan

严禁“拍脑袋加模型”。以下对照实验均在**同一套 `PDF-Compare-Bench`（120 对文档、7 大分层场景、>600 个 Ground Truth 差异 + 零变更跨生成器噪点集）**与**相同硬件环境**上执行，所有指标由统一的 1-to-1 空间+语义去重评测脚本自动产出。

### 11.1 七组可控消融对照实验设计

| 实验编号 | 实验配置（Pipeline Variant） | 组成说明 | 核心验证假设 |
|---|---|---|---|
| **Exp-0 (Baseline)** | **当前线上系统基线** | 现网 `pdf_compare/engine.py`（96 DPI + PaddleOCR v4 + ECC 平移 + SHA-256 图片 + 无限流拼接）+ `batch_verify` >16 页快比 | 建立真实基线分数，量化当前在跨生成器 FPR、扫描件 Recall、多栏/复杂表和大文档快比上的真实缺陷。 |
| **Exp-1** | **Native PDF Parsing Only** | 单次打开 `PyMuPDF + pdfplumber` + 伪粗体去重 + 乱码检测 + XY-Cut 阅读顺序 + 改进表格对齐（关闭 OCR/CV/VLM） | 测量纯原生确定性引擎的天花板（速度极快，T1/T2 应极优，T3/T4 扫描与乱码页必然暴露精确盲区）。 |
| **Exp-2** | **OCR / Document AI Only** | 全部页面 200 DPI 渲染 → `PaddleOCR` + OCR 表格回流（禁用原生层） | 验证“全走 OCR 路线”的真实代价：速度慢、CPU 占满、且在密集数字原生页引入 OCR 字符误识 FPR。 |
| **Exp-3** | **Computer Vision Only** | 96–150 DPI 渲染 → `ORB/SIFT Affine + ECC Euclidean` 配准 → 局部 SSIM + 多连通域 Diff（禁用文本与表格） | 验证纯视觉路线的边界：能发现视觉篡改与印章/图表变化，但在跨生成器版式微调/字体变化上 FPR 高，且无法区分数值 vs 版式语义。 |
| **Exp-4** | **Native + OCR (智能路由)** | Exp-1 + 按页面画像（扫描/乱码/混排 ROI）动态路由至 200 DPI 加固版 `PaddleOCR` + `zxing-cpp` | 验证“确定性优先 + 按需 OCR”相比 Exp-1 补齐 T3/T4 Recall，同时相比 Exp-2 大幅降低延迟与原生页误报。 |
| **Exp-5** | **Native + OCR + CV (融合版)** | Exp-4 + **内容锚点分段对齐** + `dHash/局部SSIM` 图片比对 + `ORB/SIFT Affine + ECC Euclidean` 配准 + **Residual Visual Masking 融合器** + 表格/矢量去重 | **当前主力生产配置**：验证引入锚点对齐、几何配准与残差视觉融合后，将 T2 跨生成器与局部顺延 FPR 压至 `<5%`，并捕获印章/图表/渲染异常。 |
| **Exp-6** | **Native + OCR + CV + VLM (局部复核)** | Exp-5 + 仅对高风险非数值文本冲突与未解释图表残差区裁剪送入 `SemanticVerifier`（默认内网 `GLM-5.3-Flash`，GPU 档可对照 `Qwen3-VL` / `Qwen2.5-VL`）+ 证据回查 | 严格检验 VLM 的**边际净收益**：对比 Exp-5 的 F1 增量、FPR 降幅、图表 Recall 提升、幻觉率、P95 延迟增量与单文档成本。 |

### 11.2 统一评测指标与准入/否决门禁（Go / No-Go Criteria）

每组实验必须输出以下完整对比表（按分层 T1–T7 分别统计 + 宏平均）：

| 评测维度 | 指标 | 上线目标门禁（Exp-5 / Exp-6） | 否决/不引入判据 |
|---|---|---|---|
| **检测准确率** | Overall Diff Precision / Recall / F1 | Precision ≥ 0.90，Recall ≥ 0.95，F1 ≥ 0.92 | 任何新增组件若导致总体 F1 提升 `< 1.0pp` 却增加 >30% 延迟或复杂度 → **拒绝引入** |
| **关键漏报红线** | **Critical Change Recall**（金额/日期/证件/保单号/现金价值单元格/二维码） | **≥ 99.0%**（T1/T2 要求 **100%**） | 任何导致 Critical Recall 低于基线或出现静默假通过的改动 → **一票否决** |
| **误报控制** | **False Positive Rate (FPR)**（尤其 T2 跨生成器零变更文档） | **≤ 5.0%**（单份零变更跨平台文档高危误报 = 0） | 视觉或模型组件引入后 T2 FPR 上升 >2pp → **拒绝引入** |
| **去重与定位** | Duplicate Diff Rate & BBox IoU@0.5 | 重复告警率 **≤ 3%**；IoU@0.5 **≥ 0.85** | 仅产出整页大框不计入合格定位 |
| **复杂文档能力** | T5 表格 GriTS-Con / T6 多栏 F1 / T7 图表 Recall | 表格 F1 ≥ 0.92；多栏 F1 ≥ 0.90；Page Alignment Acc ≥ 98% | 表格 AI 若在 T5 上未能显著优于 `PyMuPDF+pdfplumber`（<3pp）→ **暂缓引入** |
| **性能与资源** | P50 / P95 单文档耗时（20 页标准保单）、峰值 RSS 内存、VRAM | CPU 模式下原生 20 页 P95 **≤ 4s**；扫描 20 页 P95 **≤ 25s**；峰值 RAM **≤ 1.5GB** | 超过单机内存 4GB 或阻塞 API 请求 >30s 且无异步化 → **不可上线** |
| **单文档成本** | VLM 调用次数 / 单文档 Token 与算力成本 | 原生文档 **0 次** VLM；含图表/冲突文档平均 **≤ 2–5 次局部切片** | Exp-6 相比 Exp-5 若成本增加 >5× 但 F1 增益 <2pp → **仅保留为可选开关，不默认开启** |

---

## 12. Performance / Cost / Deployment Analysis

结合 `Print-Platform` 当前实际部署形态（单机 Windows/Linux、默认无 GPU、内网离线可运行、可选内网 AI 基座），对三种部署档位做量化估算（以典型 **20 页电子保单，含 2 页封面图 + 14 页原生正文 + 4 页现金价值/保单表** 为基准）：

| 维度 | 当前基线（实测/推算瓶颈） | 档位 A：纯 CPU 离线标准版（推荐默认，Exp-5） | 档位 B：CPU + 内网 AI 基座局部复核（Exp-6） | 档位 C：可选 GPU 增强版（含 PP-StructureV3 / Qwen2.5-VL-7B） |
|---|---|---|---|---|
| **硬件门槛** | 4 核 CPU / 4GB RAM（但 PaddleOCR 占内存高且慢） | **4 核 CPU / 4GB RAM（零 GPU）** | **4 核 CPU / 4GB RAM** + 内网 AI 基座 | 8 核 CPU / 16GB RAM + **单卡 GPU（12–24GB VRAM，如 L4/T4/RTX 4090）** |
| **离线包体积增量** | `backend/vendor/` 含随仓离线 `PaddleOCR` 模型目录（约 17MB）+ `PaddlePaddle` 运行时 | 保持随仓离线 `PaddleOCR` 模型，**零新增外网模型依赖** | 同档位 A | 增加 1.5GB–15GB 权重镜像 |
| **20 页典型保单耗时（原生为主）** | 手工全量：~6–12s（多次重开+96DPI 渲染+无融合）；批量 >16 页曾静默漏检 | **~2.0–4.0s**（`DocumentSession` 单次打开 + 仅 2 页图片页走 200DPI 加固 `PaddleOCR` + 级联视觉配准） | **~3.5–6.0s**（仅对 1–3 个局部差异切片并发调内网基座） | **~1.5–3.0s**（GPU 加速版面与图表） |
| **20 页纯扫描保单耗时** | 96 DPI PaddleOCR CPU ~30–60s（且精度差、无表格） | **~20–35s**（200 DPI 加固 `PaddleOCR` + `_OCR_LOCK` + OCR 表格回流） | **~22–38s** | **~3–6s**（GPU 批推理） |
| **峰值内存占用** | 1.5–2.5GB（PaddlePaddle 占大头 + 重复打开多份 Document） | **~600MB–1.0GB**（单句柄 + LRU 页图缓存及时释放） | **~600MB–1.0GB** | RAM ~2GB + VRAM 4–16GB |
| **单份文档边际推理成本** | 前端点击「全部页核对」强制发 40 张 216DPI PNG 给 AI 基座（极高负载/慢） | **¥0（纯本地 CPU）** | 仅 0–5 次局部小图/文本调用，**AI 基座负载降低 >90%** | GPU 折旧电费极低，适合日均 >5,000 份大规模扫描批跑 |
| **并发与稳定性** | 同步阻塞接口 + PaddleOCR 无锁并发隐患 | 异步任务队列/后台 Worker + ONNX Session 池化线程安全 | 同档位 A + AI 调用超时熔断（失败平滑降级不阻塞出报告） | 独立推理服务（ONNX/vLLM）+ 队列削峰 |

---

## 13. Risks & Trade-offs

| 风险项 | 严重度 | 风险说明（基于审计事实） | 缓解与权衡策略 |
|---|---|---|---|
| **1. `PyMuPDF` AGPL-3.0 协议合规风险** | **高（法务）** | `PyMuPDF` 为 AGPL-3.0 / 商业双许可。若本系统仅作内部工具且不对外提供网络访问/分发，风险可控；一旦对外提供 SaaS 或打包交付给外部客户，AGPL 网络传染条款要求开源整套后端代码或购买 Artifex 商业授权。 | 通过 `PdfBackend` 抽象层隔离 `PyMuPDF`，保持 `pypdfium2`（Apache-2.0）+ `pdfplumber`（MIT）作为可切换后端；对外商业化前完成后端切换或采购商业授权。 |
| **2. 硬编码内网凭证与接口地址** | **高（安全）** | `backend/app/services/model_scene.py:75-85` 明文包含内网 IP `10.0.131.90`、`MODEL_CLIENT_KEY="0db58f73"`、`MODEL_CLIENT_SEC="fc757f09"`。 | 立即移出代码库改为纯环境变量注入（`.env` / Secret Manager）并轮换凭证，CI 增加敏感信息扫描。 |
| **3. 过度工程化与模型堆砌风险** | **中高** | 盲目引入 Docling + MinerU + PaddleOCR-VL + TATR + 深度配准模型会导致镜像膨胀至 10GB+、纯 CPU 无法运行、依赖冲突频发且难以排障。 | 坚持 **Progressive Convergence**：优先纯代码修复与轻量 ONNX（RapidOCR + OpenCV），所有重型模型必须通过第 11 节消融实验证明 >1–2pp 净 F1 增益且无显著 FPR 反弹方可准入。 |
| **4. 视觉配准过度对齐隐藏真实版式缺陷** | **中** | 在保险保单质检场景下，页眉错位、印章飘移本身就是模板 Bug；若只看配准后指标会把真实排版缺陷抹平。 | **继承并强化当前系统最优秀的设计**：始终同时记录配准前/配准后双指标与仿射变换矩阵（平移 `dx/dy`、旋转角 `θ`、缩放比 `s`）；把整页统一偏移聚合为 `layout` 差异而非隐藏。 |
| **5. 多引擎结果相关性导致置信度虚高** | **中** | 低质量扫描件上 OCR 与像素差同时失效或同时噪声放大，若简单加权会给出错误高置信度。 | 将页面输入质量（模糊度 Laplacian 方差、DPI、字符可读率）作为置信度上限约束（Confidence Cap），低质量扫描页强制降级至 `needsReview`。 |
| **6. 异步化改造对现有前端交互的影响** | **中** | 当前 `POST /api/v1/pdf-compare/tasks` 为同步返回（前端 `App.tsx:440` 直接等待结果），大文档扫描页耗时长易超时。 | 保持 API 向后兼容：新增 `?async=true` 或对 >15 页/含扫描页返回 `202 Accepted` + 轮询 `GET /tasks/{id}`，小文档保持快速响应体验。 |

---

## 14. Phased Implementation Roadmap

### Phase 0–3 架构落地完成状态表（v1.3 已实施）

| 阶段 | 核心交付模块与能力 | 实际代码文件 | 状态 |
|---|---|---|---|
| **P0** | 废除批量 >16 页静默快比、单遍提取与伪粗体去重、乱码与图文混排路由、保留 `PaddleOCR` 升 `200 DPI + _OCR_LOCK + OCR表格回流`、`dHash+SSIM` 图片去误报、`Residual Visual Masking`、前后端口径统一与凭证清理 | `batch_verify.py`、`extract.py`、`ocr_qr.py`、`graphics.py`、`fusion.py`、`visual.py`、`model_scene.py`、`src/config/newContractRecognizer.ts` | **已完成** |
| **P1** | `DocumentSession` 单次打开 + 渲染 LRU 缓存 + `pypdfium2` 渲染切换通道、旋转与跨尺寸归一化、`XY-Cut` 多栏排序、软换行与全句字体/颜色/加粗对比、`Content Anchor` 分段顺延与图像重匹配、`ORB/SIFT + RANSAC Affine -> ECC` 级联配准 | `session.py`、`layout.py`、`anchors.py`、`extract.py`、`text_diff.py`、`graphics.py`、`fusion.py`、`visual.py`、`evidence_crop.py` | **已完成** |
| **P2** | 通用无年表识别与合并单元格展平、匈牙利最优行对齐、跨页续表拼接与分页漂移检测、`pageVisualHash` 无文字页配对、`1↔2` 拆合页跨页流式文本 Diff、`?async=true` 异步对比与取消、移除 `rapidocr-onnxruntime` 残留 | `tables.py`、`match.py`、`text_diff.py`、`pdf_compare_store.py`、`api/v1/pdf_compare.py`、`backend/pyproject.toml` | **已完成** |
| **P3** | 三因子可解释置信度与视觉交叉佐证、`SemanticVerifier` 局部复核 + 数值幻觉校验与 `final_verify.py` 硬护栏、13 场景多维度回归与基准测试集 | `semantic.py`、`visual.py`、`engine.py`、`final_verify.py`、`test_pdf_compare.py`、`test_pdf_compare_metrics.py` | **已完成** |

### Phase 0：止血与安全合规（已实施，保留 PaddleOCR）
- **P0.1 修复批量 >16 页静默假通过破口**：废除 `_fast_compare_large_pdf_bytes` 硬编码 `imageCount=0, drawingCount=0` 的逻辑；统一调用主引擎（批量模式仅按需跳过无差异页的热力图落盘），同步修复 `ignore_rules` 统计重复计数。
- **P0.2 修复前端强制 VLM 反模式与重复计数**：将 `src/config/newContractRecognizer.ts` 默认模式设为 `'auto'`，禁止对可靠原生文本页强制调用 AI 基座；统一前后端差异展示口径，消除 `baseCmp.diffCount + engDiffs.length` 重复累加。
- **P0.3 加固原生提取与保留版 `PaddleOCR` + 消除跨生成器误报 + 清理凭证与基线**：单次打开 `PyMuPDF` 并做伪粗体去重、乱码/混排路由；保留 `PaddleOCR` 并升级至 `200 DPI` + `_OCR_LOCK` 线程锁 + OCR 表格回流；图片改 `dHash + 局部 SSIM`、视觉改 `ECC Euclidean + 多连通域 + Residual Visual Masking` + 整页边距偏移聚合；移除 `model_scene.py` 明文内网密钥并修正 `doctor.py`；恢复缺失的脱敏多页样例 PDF 夹具与回归测试。

### Phase 1：内容锚点对齐与评测基线深化（后续迭代）
- **P1.1 多分辨率缓存与旋转/尺寸 `[0,1]` 全链路归一化**。
- **P1.2 落地 Content Anchor 分段对齐与 `AKAZE/ORB Affine` 粗配准级联**，扩展 `PDF-Compare-Bench` 至 120 对多场景语料。

### Phase 2：复杂表格、多栏版式与跨页对齐升级（3–4 周，按消融实验数据驱动）
- **P2.1 版面分析与多栏阅读顺序**：引入轻量 `XY-Cut` + `PP-DocLayout` ONNX，解决双栏/多栏条款交错问题。
- **P2.2 复杂表格引擎升级**：放宽 `pdfplumber` 触发条件（脱离保单年度硬绑定），按需接入 `SLANeXt` (`wired/wireless` ONNX) 处理扫描表、无线表与合并单元格；实现跨页续表拼接与无主键表相似度行对齐（匈牙利算法 / 最小权匹配）。
- **P2.3 多模态页面匹配**：升级 `match.py` 为「文本 SimHash/TF-IDF + 视觉 pHash」联合匹配，解决纯图/扫描页插删错位；支持 `1↔2` 拆合页跨页流式文本 Diff。
- **P2.4 异步任务与大文件支撑**：支持大文件异步执行、进度回报与取消。

### Phase 3：受控语义复核、图表理解与评测闭环（2–3 周，按实验 6 净收益决定）
- **P3.1 局部切片 VLM 语义复核**：仅对高风险非数值文本差异、未解释图表残差区触发局部裁剪送入内网 AI 基座（或本地 `Qwen2.5-VL`），落地 `semanticOverlay` 独立字段与证据强回查护栏。
- **P3.2 置信度校准与 Benchmark CI 门禁**：补全 120 对 `PDF-Compare-Bench` 语料，将 Precision / Recall / Critical Recall / FPR / IoU / P95 延迟接入发布前回归评测。

---

## 15. Prioritized Recommendations

### 15.1 行动优先级矩阵（Do Now / Do Next / Defer / Do Not）

| 优先级 | 动作清单 | 预期效果 |
|---|---|---|
| **Do Now（最小有效改造，P0 闭环）** | 1. 关闭 `_fast_compare_large_pdf_bytes` 静默假通过破口，统一批/手引擎，修复差异双计；<br>2. 单次打开提取 + 伪粗体去重 + 后端乱码检测与图文混排路由；<br>3. **保留离线 `PaddleOCR`**，升级 OCR/QR 渲染至 `200 DPI` + `_OCR_LOCK` 线程锁 + OCR 表格回流；<br>4. 图片改 `dHash + 局部 SSIM`，视觉改 `ECC Euclidean + 多连通域 + Residual Visual Masking` + 整页边距偏移聚合；<br>5. 解除前端硬编码强制 `model_scene`，统一差异计数口径；<br>6. 移除 `model_scene.py` 硬编码凭证，修正 `doctor.py`，恢复样例测试与 P0 回归用例。 | **零新增模型/GPU 成本**，直接消除最严重的致命漏报（批量扫描假通过）和跨生成器误报，彻底清除前端无效 AI 调用与明文密钥风险。 |
| **Do Next（P2，需 Benchmark 验证）** | 1. 接入确定性 `XY-Cut` + 轻量 `PP-DocLayout` ONNX 与 `SLANeXt` ONNX 解决多栏与合并单元格/扫描表（参考 `DocLayNet` 标注规范但不盲套英文权重）；<br>2. 实现跨页续表拼接与「文本+视觉」双模态页面匹配；<br>3. `POST /pdf-compare/tasks` 异步化；<br>4. 隔离 `PyMuPDF` 抽象层并验证 `pypdfium2` 替代可行性。 | 系统从“保险保单专用规则工具”升级为**真正通用、可扩展的多类型 PDF 对比平台**，覆盖复杂财报、多栏条款与跨页重排。 |
| **Defer（P3，条件触发）** | 1. 局部图表与语义等价的 `SemanticVerifier` 复核（默认先接内网 `GLM-5.3-Flash`，仅当 Exp-6 证明相比 Exp-5 净 F1 提升 ≥2pp 且幻觉率 <1%）；<br>2. 若后续配备 GPU 服务器且扫描复杂版式占比 >30%，再按需单选引入 `PaddleOCR-VL` / `PP-StructureV3` 或私有化 `Qwen3-VL` / `Qwen2.5-VL`。 | 控制成本与运维复杂度，拒绝为 5% 边角场景支付 10× 基础设施税。 |
| **Do Not（明确否决）** | 1. **禁止**在 Layer 2B 同时混装 `PaddleOCR-VL` + `MinerU` + `Docling` 多个重叠重型框架，也禁止在纯 CPU 默认环境下将重型 VLM 设为默认 OCR/表格引擎；<br>2. **禁止**用通用 VLM（GLM / Qwen3-VL / GPT / Gemini）替代原生 PDF 解析作为主引擎，或将公有云 VLM 接入含客户 PII 的生产保单流水线；<br>3. **禁止**在未加动态路由闸门的情况下静态并行全量跑 Layer 2A + 2B，也禁止采用多引擎简单多数投票；<br>4. **禁止**当前阶段引入无成熟生产封装的重型学术模型（如 WACV 2025 TCD / LoFTR）或为了拆分而拆分微服务。 | 避免幻觉漏报、CPU 算力雪崩、合规事故与架构膨胀。 |

---

## 16. References & GitHub Repositories

### 16.1 核心论文与 Benchmark 来源

1. **OmniDocBench (CVPR 2025)** — Ouyang et al., *"OmniDocBench: Benchmarking Diverse PDF Document Parsing with Comprehensive Annotations"*, CVPR 2025.  
   GitHub: `https://github.com/opendatalab/OmniDocBench`
2. **PubTables-1M & Table Transformer (TATR) (CVPR 2022)** — Smock, Pesala & Abraham, *"PubTables-1M: Towards Comprehensive Table Extraction from Unstructured Documents"*, CVPR 2022.  
   GitHub: `https://github.com/microsoft/table-transformer`
3. **GriTS (Grid Table Similarity)** — Smock et al., *"GriTS: Grid Table Similarity Metric for Table Structure Recognition"*, ICDAR 2023 (arXiv:2203.12555).  
   GitHub: `https://github.com/microsoft/table-transformer`
4. **DocLayNet (KDD 2022)** — Pfitzmann et al., *"DocLayNet: A Large Human-Annotated Dataset for Document-Layout Segmentation"*, KDD 2022.  
   GitHub: `https://github.com/DS4SD/DocLayNet`
5. **VisualDiff & Enron Revisions (ICDAR 2013)** — Jain & Doermann, *"VisualDiff: Document Image Verification and Change Detection"*, ICDAR 2013.
6. **Text Change Detection in Multilingual Documents (WACV 2025)** — Park et al. (Samsung SDS), *"Text Change Detection in Multilingual Documents Using Image Comparison"*, IEEE/CVF WACV 2025.
7. **FUNSD (ICDAR 2019)** — Guillaume Jaume et al., *"FUNSD: A Dataset for Form Understanding in Noisy Scanned Documents"*, ICDAR-OST 2019.
8. **DocVQA (WACV 2021)** — Mathew, Karatzas & Jawahar, *"DocVQA: A Dataset for VQA on Document Images"*, WACV 2021.
9. **ChartQA (ACL 2022)** — Masry et al., *"ChartQA: A Benchmark for Question Answering about Charts with Visual and Logical Reasoning"*, ACL Findings 2022.  
   GitHub: `https://github.com/vis-nlp/ChartQA`
10. **DIBCO Series (ICDAR)** — Document Image Binarization Contest (2009–2019), ICDAR Benchmark Series.
11. **ECC Image Alignment (IEEE TPAMI 2008)** — Evangelidis & Psarakis, *"Parametric Image Alignment Using Enhanced Correlation Coefficient Maximization"*, IEEE TPAMI 2008.
12. **SSIM (IEEE TIP 2004)** — Wang et al., *"Image Quality Assessment: From Error Visibility to Structural Similarity"*, IEEE TIP 2004.

### 16.2 核心开源引擎与工具仓库

| 项目 | GitHub / 官方地址 | 协议 | 核心用途 |
|---|---|---|---|
| **PyMuPDF** | `https://github.com/pymupdf/PyMuPDF` | AGPL-3.0 / 商业 | 原生 PDF 解析与渲染（当前在用） |
| **pypdfium2** | `https://github.com/pypdfium2-team/pypdfium2` | Apache-2.0 / BSD-3 | 商用友好型原生 PDF 解析与高一致性渲染 |
| **pdfplumber** | `https://github.com/jsvine/pdfplumber` | MIT | 精细几何与有线/半线表格提取（当前在用） |
| **PDF.js** | `https://github.com/mozilla/pdf.js` | Apache-2.0 | 浏览器端 PDF 预览渲染（当前在用） |
| **PaddleOCR (PP-OCRv5 / PP-StructureV3 / PaddleOCR-VL)** | `https://github.com/PaddlePaddle/PaddleOCR` | Apache-2.0 | 中英文 OCR、版面分析、SLANeXt 表格识别与轻量文档 VLM |
| **RapidOCR** | `https://github.com/RapidAI/RapidOCR` | Apache-2.0 | ONNX Runtime 跨平台轻量 CPU OCR（支持 PP-OCRv4/v5） |
| **RapidTable** | `https://github.com/RapidAI/RapidTable` | Apache-2.0 | ONNX Runtime 轻量表格结构识别（SLANet/SLANeXt/Unitable） |
| **Docling** | `https://github.com/docling-project/docling` | MIT | IBM 模块化 Document AI 解析框架（DocLayNet + TableFormer） |
| **MinerU** | `https://github.com/opendatalab/MinerU` | Modified Apache-2.0 | 复杂 PDF/学术/多栏结构化解析 |
| **zxing-cpp** | `https://github.com/zxing-cpp/zxing-cpp` | Apache-2.0 | 高精度条码与二维码解码（当前在用） |
| **OpenCV** | `https://github.com/opencv/opencv` | Apache-2.0 | 图像特征匹配（AKAZE/ORB）、仿射/ECC 配准、SSIM 与连通域分析 |
| **Qwen2.5-VL / Qwen3-VL** | `https://github.com/QwenLM/Qwen2.5-VL` | Apache-2.0（依具体权重卡） | 可私有化部署的多模态视觉理解与图表复核模型 |

### 16.3 本次审计核查的仓库关键源码索引

- 后端核心引擎：`backend/app/services/pdf_compare/{engine.py, extract.py, match.py, normalize.py, text_diff.py, tables.py, graphics.py, visual.py, ocr_qr.py}`
- 后端 API 与存储：`backend/app/api/v1/{pdf_compare.py, pdf.py}`、`backend/app/services/pdf_compare_store.py`、`backend/app/models/pdf_compare.py`
- 后端批量与终验：`backend/app/services/{batch_verify.py, batch_pipeline.py, batch_runner.py, final_verify.py, vision.py, model_scene.py, evidence_crop.py, ignore_rules.py}`
- 前端解析与工作台：`src/App.tsx`、`src/components/RealPdfDualViewer.tsx`、`src/config/newContractRecognizer.ts`、`src/utils/{pdfBrowser.ts, localOcr.ts, pageElements.ts, pdfReconciler.ts, pdfImagePlacement.ts, diffEngine.ts}`
- 测试与依赖配置：`backend/pyproject.toml`、`package.json`、`backend/tests/{test_pdf_compare.py, test_pdf_compare_metrics.py, test_batch_verify.py, test_model_scene.py}`、`backend/tests/fixtures/pdf_compare_corpus/README.md`、`scripts/doctor.py`、`deploy/Dockerfile.backend`
