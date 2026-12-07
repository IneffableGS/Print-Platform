# 面向保险 PDF 的高精度、低资源、可审计、Fail-Closed PDF 差异检测引擎演进规划（Engine v3.0 Master Plan）

> **日期**：2026-12-07
> **目标定位**：面向保险 PDF 的高精度、低资源、可审计、Fail-Closed PDF 差异检测引擎
> **技术路线**：原生 PDF 确定性内核（i-net PDFC / GlobalVision 范式） + 去模型化轻量化文档理解与交互思想（TextIn / DocMind / Draftable 架构思想）；主链路 **0 重型视觉神经网络、按需局部光栅化**；现有 `PaddleOCR` 严格保留为损坏 CMap / 纯图 / 未覆盖扫描 ROI 的离线冷门按需兜底。

---

## 一、五层能力架构与边界契约

遵循**自底向上单向依赖原则**（L5 → L4 → L3 → L2 → L1），下层严禁反向依赖上层风控规则、文档策略或 LLM；L1 解释层对 L2 裁决层严格只读。

```mermaid
flowchart TB
    L1["L1 差异解释与审计层 (Read-Only)\nDiffCards 同句修订卡片 | 五级低噪分层 | 按需字符级 BBox | 受控内网 LLM 语义折叠 | 证据裁剪与审计导出"]
    L2["L2 确定性风险裁决层 (Single Source of Truth)\nEvidenceLedger 不可变证据账本 | Fusion 证据关系图 | DocPolicies 风控与核心核验 | Fail-Closed 四态裁决 | ignore_rules 非破坏豁免"]
    L3["L3 逻辑文档理解层 (LogicalDocument IR)\n高频聚类页眉/页脚/边栏剥离 | 章节锚点跨页逻辑正文流 | 矢量拓扑与跨页逻辑表 | 排版健康度体检"]
    L4["L4 原生 PDF 确定性检测层\nPyMuPDF 原生文本/字体/伪粗体/坏码 | get_drawings 矢量/印章/复选框 | 原生对象级 ROI 视觉与 QR | PDF 内部对象与国密 SM2/SM3 签章 | 冷门按需 OCR"]
    L5["L5 资源与运行时基础层\nDocumentSession 有界 LRU | 阶段性内存释放 | Per-Slot Spawn 进程池与硬杀超时 | Worker 级 DB 复用与 RSS 熔断 | 统一特性开关与指标剖析"]

    L1 --> L2
    L2 --> L3
    L3 --> L4
    L4 --> L5
```

### 1.1 五层职责与代码边界

| 能力层 | 核心职责与硬约束 | 代码模块边界（现有 / 新增） |
| :--- | :--- | :--- |
| **L1 差异解释与审计层** | 同句差异卡片归并（红删绿增）、五级低噪分层、按需字符级精确坐标反投、内网 LLM 只读语义提示、证据截图与导出；**严禁修改确定性 `risk`/`verdict`**。 | `char_bbox.py`(新), `llm_triage.py`, `evidence_crop.py`, `report_export.py`, `src/types/pdfCompare.ts`, `src/utils/pdfCompareHelpers.ts`, `src/components/RealPdfDualViewer.tsx` |
| **L2 确定性风险裁决层** | 唯一裁决真相源：`EvidenceLedger` 不可变证据与关系边、`fusion.py` 跨源互证/冲突、领域策略（`PolicyContractPolicy` / `ProductManualPolicy`）、四态裁决（`FAIL > INCOMPLETE > REVIEW_REQUIRED > PASS`）、`ignore_rules` 非破坏豁免。 | `evidence.py`, `fusion.py`, `verdict_contract.py`, `semantic.py`, `doc_policies/*`, `ignore_rules.py`, `final_verify.py`, `records.py` |
| **L3 逻辑文档理解层** | 物理页 → `LogicalDocument` IR：零模型多页坐标聚类剥离 Chrome、章节锚点切节与跨页逻辑流、基于 `get_drawings()` 的矢量交点/斑马纹跨页逻辑表、单/双侧排版健康度体检。 | `logical_doc.py`(新), `chrome_stripper.py`(新), `vector_table.py`(新), `layout_health.py`(新), `prose_rules.py`(新), `layout.py`, `anchors.py`, `match.py`, `reflow.py`, `text_diff.py`, `tables.py` |
| **L4 原生 PDF 确定性检测层** | 原生文本/字体/伪粗体/局部 CMap 坏码、矢量/嵌入图/矢量印章 ROI/复选框、对象级 ROI QR 解码与分层视觉、PDF 内部对象与 ByteRange/SM2/SM3 国密签章、冷门按需 PaddleOCR。 | `extract.py`, `normalize.py`, `graphics.py`, `visual.py`, `ocr_qr.py`, `objects.py` |
| **L5 资源与运行时基础层** | `DocumentSession` 单次打开与有界 LRU、大对象分阶段释放、Per-Slot `spawn` 子进程隔离与超时硬杀、Worker 级 DB Engine 复用、OCR 后 RSS 软阈值主动回收、特性/回滚开关与基准剖析。 | `session.py`, `engine.py`, `config.py`, `batch_runner.py`, `batch_worker.py`, `batch_pipeline.py`, `batch_verify.py` |

### 1.2 必须完整保留的既有底座不变式
1. **`EvidenceLedger` 不可变性与关系拓扑**：融合/语义层只做链接、互证、解释或标冲突，严禁静默删除原始检测证据。
2. **`Fail-Closed` 四态裁决优先级**：`FAIL > INCOMPLETE > REVIEW_REQUIRED > PASS`；解析异常、坏字体未恢复、OCR/QR 失败、不确定配对、未覆盖扫描图均不得输出 `PASS`。
3. **PDF 底层对象与国密签章**：保持全 xref 发现（含无 AcroForm 的 BJCA/国密签章）、ByteRange 反影子替换、签后增量检测、零依赖 SM2/SM3 验签与诚实 `partial_gm` 标注。
4. **`gt-v1.0.0` 冻结集不可变**：严禁修改 `backend/tests/ground_truth/baseline/` 冻结文件，严禁针对 `blind_test` 调参；新增变异集独立建设为 `gt-v2.0.0`。
5. **前后端增量兼容契约**：保留顶层平铺 `diffs[]` 与所有既有字段，`diffCards[]`、`noiseTier`、`oldCharBBoxes`/`newCharBBoxes`、`layoutHealth`、`llmSemanticHint` 均以纯可选增量方式引入，确保 `ignore_rules.py`、`records.py`、`baseline_eval.py` 与存量数据零破坏。

---

## 二、现状核心缺陷与资源热点基线索引

### 2.1 P0 / P1 精度短板清单
1. **[P0] 表格表头单位/文本双重漏报**：`tables.py:_match_columns` 与 `_diff_one_table` 不比对表头文本，同时 `text_diff.py:_units` 屏蔽整张 `table["bbox"]`（含表头）。
2. **[P0] 无主键匈牙利回退静默跳过主键列**：`tables.py:1800-1801` 在非 keyed 回退模式仍 `continue` 跳过 `keyColumn`。
3. **[P0] `PAGE_FOOTER_RE` / `MARGIN_SIDEBAR_RE` 无几何约束误杀业务数据**：`normalize.py:96-113` + `text_diff.py:114-121` 将受益分数 `1/2→1/3` 与裸标题“保险单/现金价值表”降级为低风险页脚。
4. **[P0] 60–128 页顺延翻页断裂与 `uncertain` 死代码**：`reflow.py:202` 允许 `uncertain` 入窗但 `209` 行缺分支；`1:1` 级联溢行不触发种子；超 16–20 页触碰 `_MAX_REFLOW_DP_CELLS=250_000` 静默中止无覆盖告警。
5. **[P0] 局部字体 ToUnicode/CMap 损坏逃逸**：`extract.py:_is_garbled_native_text` 仅按整页可读率 `<0.65` 判定，单一子集字体损坏或 `\ufffd` 被放行。
6. **[P0] 打印模板排版事故全盲区**：缺失文字重叠、PDF 裁剪路径/单元格/版心文字截断溢出、矢量 `seqno` 遮挡检测及红字/免责粗体丢失精准识别。
7. **[P1] 矢量表格拓扑与跨页拼接缺陷**：缺 `get_drawings()` 交点建表（1-rect/0 宽线/虚线/斑马纹/非首列 `rowspan`/3 行表头）；`supplement_pdfplumber` 传 `cell_boxes=[]` 无 `rot_mat`；表尾注释阻断续表拼接；`fusion.py` 单行校验误判换行单元格。
8. **[P1] 伪粗体漏去重与 `bold_changed` 误报**：`extract.py:589-596` 仅比较紧邻 `last_kept` 且未标记 `pseudoBold`。
9. **[P1] 矢量印章内容盲区与复选框双报**：`graphics.py:719` 矢量印章 `sha256=""/thumb=None` 不验内容；`graphics.py:867` 丢弃已检出复选框致双报。
10. **[P1] 语义层缺否定词护栏 & `PolicyContractPolicy` 未覆写 `adjust_diff_risk()`**。

### 2.2 60–128 页原生保单资源热点清单
1. **Pass 1（72 DPI 全页 dHash）**：`extract.py:_page_visual_hash` → `session.render_dhash(72)` 对每页原生文本页强制渲染并丢弃。
2. **Pass 2（150 DPI 全页 QR 误触发陷阱）**：`extract.py:1171` 仅过滤 `>=25%` 页面积底图，任意小 Logo 触发 `ocr_qr.py:748` 全页 150 DPI 渲染 + `zxingcpp` 扫全页。
3. **Pass 3（96 DPI 全页视觉 + 3 通道 float32 SSIM）**：`visual.py:790,92-108` 每次 `_ssim` 分配 ~100 MB 瞬态 BGR float32 张量。
4. **`pdfplumber` 误触发**：`tables.py:_looks_tabular` 对含 >=2 整数与 >=2 小数的正文页拉起纯 Python `pdfminer.six` 解析。
5. **`objects.py` 全量 xref 字符串化与大 Buffer 拷贝**：`objects.py:772-776` 逐一 `xref_object(xr, compressed=False)`，签章摘要拷贝整份 PDF bytes。
6. **批处理外围重复开销**：`batch_verify.py` 双跑 `extract_policy_core_checks`、`batch_pipeline.py` 重算 SHA-256、`evidence_crop.py` 重开双 PDF、`batch_worker.py` 逐单新建销毁 SQLAlchemy Engine、冷门 OCR 触发后 worker 长期驻留 450–900 MB RSS。

---

## 三、统一特性开关与回滚契约（`backend/app/core/config.py`）

所有新能力均挂接确定性配置开关（环境变量可覆盖），确保任意单模块可在 5 分钟内无损回滚：

| 配置字段（`Settings`） | 默认值（演进完成后） | 对应阶段 | 回滚行为 |
| :--- | :--- | :--- | :--- |
| `pdf_compare_skip_native_dhash` | `True` | Phase 1 | `False` 恢复全页 72 DPI dHash |
| `pdf_compare_qr_roi_only` | `True` | Phase 1 | `False` 恢复全页 150 DPI QR 扫描 |
| `pdf_compare_grayscale_ssim` | `True` | Phase 1 | `False` 恢复 3 通道 BGR float32 SSIM |
| `pdf_compare_logical_flow` | `True` | Phase 2 | `False` 回退局部 `reflow` 窗口路径 |
| `pdf_compare_vector_tsr` | `True` | Phase 2 | `False` 回退 PyMuPDF/pdfplumber 原建表 |
| `pdf_compare_visual_mode` | `"native_roi_fast"` | Phase 2 | `"strict_full_raster"` 强制全页 96 DPI 视觉 |
| `pdf_compare_char_bbox` | `True` | Phase 3 | `False` 回退句/块级 BBox |
| `pdf_compare_layout_health` | `True` | Phase 3 | `False` 关闭排版健康度体检 |
| `pdf_compare_llm_semantic_fold` | `True` | Phase 3 | `False` 关闭 LLM 语义折叠提示 |
| `batch_worker_rss_recycle_mb` | `850` | Phase 2 | `0` 关闭 RSS 主动回收（仅保留 `max_tasks_per_child`） |

---

## 四、Phase 0 → Phase 6 详细实施路线与验收门禁

### Phase 0：工程基线与实施准备（3–4 人日）
- **任务拆解**：
  1. 在 `backend/app/core/config.py` 新增统一特性开关（Phase 0 先声明并保持兼容默认值，不改变现网行为）。
  2. 新增可复用基线剖析脚本 `backend/scripts/benchmark_pdf_compare.py`：生成/加载 60–128 页合成原生保单对（含模拟跨引擎微差、表格、页眉/Logo/QR），输出分阶段耗时、MuPDF 渲染次数、峰值 RSS、diff 统计与覆盖度快照。
  3. 跑通既有 `pytest` 核心测试与 `gt-v1.0.0` 基线评测（只读，不动 `baseline/`），固化 Phase 0 量化基线数据。
- **改动边界**：`backend/app/core/config.py`、`backend/scripts/benchmark_pdf_compare.py`（新）、`backend/tests/test_config_batch_settings.py`。
- **Exit Gate**：`pytest` 全绿；`gt-v1.0.0` 基线通过；输出并归档 Phase 0 耗时/渲染次数/峰值 RSS 基线快照。

### Phase 1：P0 漏报治理与快速性能优化（10–12 人日）
- **任务拆解**：
  1. **P0 精度修复**：
     - `tables.py`：`_diff_one_table` 新增表头配对文本/单位比对（发射 `kind="header_change"`）；仅在 `match_mode == "keyed"` 时跳过主键列；修复 `supplement_pdfplumber` 透传 `cell_boxes` 与 `rot_mat`。
     - `normalize.py` + `text_diff.py`：`is_page_footer` / `_classify_with_evidence` 引入边缘带几何约束（中心区 `1/2→1/3` 与裸标题绝不降级）；扩展 `PAGE_FOOTER_RE` 覆盖“第N页共M页”、扩展 `MARGIN_SIDEBAR_RE` 支持 100–999 页；纯页码差异标 `informational=True`。
     - `reflow.py`：修复 `202-209` 行 `uncertain` 死代码分支；超 `_MAX_REFLOW_DP_CELLS` 中止时显式上报 `budgetExceeded` 以便 `engine.py` 记录 `uninspected_regions`。
     - `extract.py`：新增按子集字体维度的 CMap 坏码 / `\ufffd` 检测（`garbledFontRegions`），扩充 `_READABLE_CHAR` 涵盖常见数学/表格符号与 `_NONCHAR_RE` 隐形控制符。
     - `semantic.py`：在 `run_semantic_verification` 增加 `NEGATION_TOKEN_RE`、`INSURER_ENTITY_RE`、`BUSINESS_KV_LABEL_RE` 硬门禁。
  2. **高 ROI 资源优化**：
     - `extract.py`：受 `pdf_compare_skip_native_dhash` 控制，健康原生文本页跳过 72 DPI `render_dhash`。
     - `extract.py` + `ocr_qr.py`：识别跨页重复小图 `repeatedSmallAssetXrefs`；受 `pdf_compare_qr_roi_only` 控制，QR 解码改为仅对候选嵌入图/矢量密区做局部 ROI 裁切解码（失败或全页扫描页才退全页）。
     - `visual.py`：受 `pdf_compare_grayscale_ssim` 控制，`_ssim()` 改为单通道灰度 `float32` + 快速色度最大差校验。
     - `objects.py`：`_collect_signatures` 改 `not xref_is_stream` + `xref_get_key` 快速筛选；ByteRange 校验改 `memoryview` 流式哈希零拷贝。
     - `batch_verify.py` / `batch_pipeline.py` / `batch_worker.py`：消除 `policy_contract` 核心字段双跑；复用 `compare_result` SHA-256；`batch_worker` 进程级复用 SQLAlchemy Engine。
- **Exit Gate**：
  - `gt-v1.0.0` 100% 无损通过 + 新增 Phase 1 P0 回归单测全绿（表头单位、无主键列、分数 `1/2→1/3`、局部坏字体、否定词拦截 100% 召回）；
  - 基准 100 页原生保单 P95 耗时降幅 **≥ 45%**，MuPDF 渲染次数降幅 **≥ 50%**，峰值 RSS 降幅 **≥ 25%**。

### Phase 2：核心架构升级（22–28 人日）
- **任务拆解**：
  1. **L3 `LogicalDocument` IR + 零模型 Chrome 剥离**：新增 `logical_doc.py`、`chrome_stripper.py`、`prose_rules.py`；全页空间哈希伪粗体去重并保留 `pseudoBold`；多页归一化坐标高频聚类剥离页眉/页脚/页码/边栏（含页眉实体/保单号变更反向升级护栏）。
  2. **跨页逻辑流主干**：章节/条款锚点 LCS 切节 → 跨页未终结段无缝拼接（保留多页 `PhysicalSegment`）→ 节内 Myers/带状对齐；修复 `match.py:_is_monotone_bracketed` 支持恒定页偏移；接入 `anchors.py` 到 `text_diff.py` 消除级联位错；对接 `logicalFlowCoverage` 与 `Fail-Closed`。
  3. **矢量表格拓扑归一化**：新增 `vector_table.py`（基于 `get_drawings()` 实现 1-rect 拆边、0 宽线、虚线合并、斑马纹无框表、并查集求任意列 `rowspan`/`colspan`、1–3 行多级表头树、单元格文本守恒核验）；加固跨页续表拼接（剔除表注干扰、无表头续接、通用业务主键/复合键、合计行隔离）；修复 `fusion.py` 多行单元格 `table_structure_degraded` 误判与整行解释框。
  4. **原生对象级轻量视觉防线与内存生命周期治理**：`graphics.py` 补齐矢量印章 150 DPI 局部 ROI 感知哈希+像素校验、修复复选框双报与 $O(D^2)$、新增 `seqno` 矢量盖字遮挡检出；`visual.py` 上线 `native_roi_fast` / `strict_full_raster` 双模式；分阶段释放 `drawings`/`thumb`/`old_bytes`；`evidence_crop.py` 复用 `DocumentSession`；`batch_worker.py` 落地 `batch_worker_rss_recycle_mb` RSS 软回收。
- **Exit Gate**：
  - `gt-v1.0.0` 100% 无损通过 + 顺延翻页/矢量表/矢量印章/遮挡专项测试 100% 召回；
  - 跨引擎非实质 FPR 降幅 **≥ 70%**；60–128 页原生保单 P95 耗时 **≤ 8–15s**；原生任务单 worker 峰值 RSS **≤ 280 MB**。

### Phase 3：精确定位与智能展示（14–18 人日）
- **任务拆解**：
  1. **按需字符级精确 BBox 反投（`char_bbox.py`）**：常规保持 `dict`，仅对差异块局部 `get_text("rawdict", clip=...)` 精确映射字符级框 `oldCharBBoxes`/`newCharBBoxes` 及跨页续句 `oldExtraBoxes`/`newExtraBoxes`。
  2. **排版健康度体检（`layout_health.py`）**：文字异常重叠（排除伪粗体/上下标）、PDF `clip`/单元格/版心文字截断溢出、跨引擎字体族等价表 + 红字警示丢失/免责加粗丢失/字号突变。
  3. **修订卡片 + 五级低噪分层 + 前端适配**：后端产出增量 `diffCards[]` 与 `noiseTier`；遵循 `AGENTS.md` 先审读并同步更新 `DESIGN.md`，再升级 `src/types/pdfCompare.ts`、`src/utils/pdfCompareHelpers.ts`、`src/components/RealPdfDualViewer.tsx`（分级着色高亮、同句红删绿增修订卡片、低噪折叠区、卡片级 `llmAssist` 注释与快速豁免按钮接线）。
  4. **受控内网 LLM 语义折叠**：升级 `llm_triage.py`（落地 `allowExternalModel` 内网锁、`promptHash` 内容缓存、分批聚合、非数值/非否定词/非实体硬门禁、只读 `SEMANTIC_EQUIVALENT`/`SUBSTANTIVE` 标签）。
- **Exit Gate**：单字/单数字定位 IoU ≥ 0.65；排版事故召回 = 100%；LLM 红线字段误折叠率 = 0%；前端 `tsc` + `vitest` 全绿。

### Phase 4：全链路质量与安全强化（10–14 人日）
- **任务拆解**：
  1. 签章与 PDF 对象全链路安全复核（SM2/SM3/ByteRange/签后增量/AcroForm/OCG/附件）。
  2. 证据账本与裁决一致性加固：修复 `refine_semantic_diffs` 静默删除改为 `EvidenceLedger` 记边；补齐 `PolicyContractPolicy.adjust_diff_risk()`、双侧大小写金额背离告警、受益人顺位/比例解析；对齐前后端 `ignore_rules` 匹配逻辑（补齐前端 `fieldKey`/`fieldLabel`）；暴露顶层 `uninspectedRegions`。
  3. 建设 `gt-v2.0.0` 14 类保险致命篡改变异集（M-01 ~ M-14）与端到端故障注入测试套件（损坏/加密 PDF、OCR 异常、LLM 超时与恶意覆写裁决响应、单槽 worker 超时/崩溃隔离）。
- **Exit Gate**：`gt-v1.0.0` + `gt-v2.0.0` 致命召回 **= 100%**；Fail-Closed 违规数 **= 0**；故障注入全绿。

### Phase 5：生产性能与稳定性验收（6–8 人日）
- **任务拆解**：
  1. 真实脱敏/本地只读业务样本 `native_roi_fast` vs `strict_full_raster` 双轨全量对拍。
  2. 并发压测与 12–24h 长稳运行验证（混入冷门 OCR 触发与主动回收，校验 RSS 无漂移、临时目录与 FD 无泄漏、0 超时）。
  3. 灰度放量与 5 分钟开关回滚演练 + 存量历史任务详情兼容性验证。
- **Exit Gate**：双轨漏报 **= 0**；长稳压测零泄漏零卡死；回滚演练通过。

### Phase 6：正式发布与持续治理（3–5 人日）
- **任务拆解**：
  1. 同步更新 [PRODUCT.md](file:///d:/Print-Platform/PRODUCT.md)、[AGENTS.md](file:///d:/Print-Platform/AGENTS.md)、[ARCHITECTURE.md](file:///d:/Print-Platform/ARCHITECTURE.md)、[DESIGN.md](file:///d:/Print-Platform/DESIGN.md)、[development-log.md](file:///d:/Print-Platform/development-log.md)、[ROADMAP.md](file:///d:/Print-Platform/ROADMAP.md)。
  2. 固化 `gt-v1.0.0` + `gt-v2.0.0` + 性能/RSS 回归门禁至常规发布检查脚本与线上新案例脱敏沉淀流程。
- **Exit Gate**：文档与代码 100% 一致，全量回归与发布门禁绿灯。
