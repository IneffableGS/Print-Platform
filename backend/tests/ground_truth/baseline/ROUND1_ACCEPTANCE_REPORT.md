# Print-Platform Round 1 验收报告（上游感知底座与性能治理）

> **阶段范围**：长文档性能与内存峰值治理 + P0-1 全局页面匹配 + P0-2 安全双通道视觉配准  
> **数据隔离声明**：本报告所有评测数据严格基于 `dev`（16 对）与 `val`（13 对，含真实 54p vs 56p 跨版本保单 `REAL-VAL-PAIR-2026509234238988`）运行得出；**`blind_test` 盲测集全程零运行、零读取、零分析**，Phase 0-C 冻结产物（`dev_val_detailed_results.json`、`blind_test_frozen_aggregate.json`）保持原样未修改。

---

## 一、核心验收结论摘要

| 维度 | Phase 0-C 基线 | Round 1 实测 | 变化 / 达标状态 |
| --- | --- | --- | --- |
| **`REAL-VAL-PAIR` 单次耗时（54p vs 56p）** | `380.03s`（超时 `>300s` 红线） | **`180.54s`**（安全余量 `>119s`） | **`-52.5%`**（提速 `2.10x`，**达标**） |
| **`REAL-VAL-PAIR` 独立子进程峰值 RSS** | `5435.45 MB`（`~5.31 GB`） | **`2360.93 MB`**（`~2.31 GB`） | **`-56.6%`**（节省 `3.00 GB`，**达标**） |
| **`REAL-VAL-PAIR` 页面匹配命中率** | `4 / 12`（`33.3%`） | **`12 / 12`（`100.0%`）** | **`+66.7 pp`** |
| **`dev`（n=16）页面匹配准确率** | `0.9840`（`185/188`） | **`1.0000`（`188/188`）** | **`+1.60 pp`** |
| **`val`（n=13）页面匹配准确率** | `0.8980`（`88/98`） | **`0.9898`（`97/98`）** | **`+9.18 pp`** |
| **`dev + val`（n=29）页面匹配准确率** | `0.9545`（`273/286`） | **`0.9965`（`285/286`）** | **`+4.20 pp`** |
| **`dev`（n=16）严格精确率 / 召回率** | `0.6897` / `1.0000` | **`0.7692` / `1.0000`** | 精确率 **`+7.95 pp`**，召回无退化 |
| **`val`（n=13）裁定准确率 / 严格精确率** | `0.6923` / `0.2581` | **`0.7692` / `0.3019`** | 裁定 **`+7.69 pp`**，精确率 **`+4.38 pp`** |
| **Fail-Closed 违规数（`dev` / `val`）** | `0` / `1`（P0-5 对象级未实现样本） | **`0` / `1`**（无新增违规） | `dev` 保持 `0` |
| **全量回归测试套件（6 份测试文件）** | — | **`72 passed`**（`0 failed`） | **全部通过** |

---

## 二、任务 1：长文档性能与峰值内存根因治理

### 1.1 实测根因定位（先剖析后优化）

通过对真实跨版本保单 `REAL-VAL-PAIR-2026509234238988`（旧版 54 页 vs 新版 56 页）进行分阶段耗时与内存剖析，定位到以下五大核心瓶颈：

1. **`page.get_text("dict")` 与全分辨率大图解压瓶颈**：
   - Phase 0-C 中 `extract_old` 耗时达 `88.73s`，仅 `get_text("dict")` 默认携带 `TEXT_PRESERVE_IMAGES` 就占用 `86.82s`；
   - `extract_images` 对超过 400 万像素大图（如 `18458x12991` PNG、`6066x4291` 与 `4950x7007` 扫描图）调用全分辨率 `pymupdf.Pixmap(doc, xref)`，单张即可触发 `719 MB x 3` 瞬时分配。
2. **`page.get_image_rects(xref)` 与 `doc.extract_image(xref)` 隐藏流解码瓶颈**：
   - 实测 `page.get_image_rects(xref)` 在 PyMuPDF 内部重复触发图像流解码（OLD 54 页耗时 `28.54s`、NEW 56 页耗时 `17.75s`），且在模板底图扫描和页面图像提取中各执行一遍；而 `page.get_image_info(hashes=False, xrefs=False)` 仅 `0.004s / 5p`（`>650x` 加速），`doc.xref_stream_raw(xref)` 扫描全 54 页去重流仅 `0.035s`。
3. **跨页模板底图未过滤触发冗余全页 OCR & QR 解码**：
   - OLD（`xref=2/28/34`）与 NEW（12 个模板背景 `xref`）存在跨页重复装饰底纹图；此外纯模板底图页原无需 200 DPI QR 渲染。
4. **PaddleOCR 超宽扫描行 SVTR 二次膨胀 + OneDNN Cache 抖动**：
   - OLD 第 12–52 页实为横向双栏扫描合同（包含 41 页仅有 10 字页眉原生文字 + 整页 `6066x4291` 黑白扫描正文图，及 4 页封面/封底纯扫描页，加 NEW 的 15 页 `garbledNativeText`/纯扫描页共 **60 页真实需要 OCR**）。
   - 单行检测框长宽比高达 `w/h = 59.4–72.9`（`1208x20`、`1167x16`），`PP-OCRv4 text_recognizer` 将整批输入填充至 `imgW = 3500px`，叠加尾批尺寸变化导致 OneDNN `mkldnn_cache_capacity=10` 反复失效重编译，内存冲高至 `5435 MB` 且单页耗时 `7–10s`。
5. **渲染缓存缺乏字节级上界**：
   - 原 `DocumentSession` 仅按张数（`max_cached_renders=64`）缓存大图，缺少字节上限，百页文档高 DPI 图像长期驻留内存。

### 1.2 实施的架构级优化（严格限定 `session.py` / `graphics.py` / `extract.py` / `ocr_qr.py`）

- **`session.py`**：新增 `max_cached_bytes=64 MB` 双上界 LRU 缓存驱逐策略（字节+页数双重约束）、`render_page(..., cache=True, copy=True)` 控制零拷贝与缓存开关，以及轻量复用的 `render_dhash(page_number, dpi=72)`（不污染 `_render_cache` 与 `render_count`）。
- **`extract.py`**：
  - 设置 `_TEXT_DICT_FLAGS = pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_PRESERVE_IMAGES`，关闭 `get_text("dict")` 无意义的全文内嵌图像解码；
  - 新增 `_scan_document_image_rects(doc)`，整份文档仅扫描一次并同步完成跨 `>=3` 页且占地 `>=25%` 的重复模板背景 `repeatedBgXrefs` 识别与页级 `bbox` 映射复用，消除二次遍历与全页背景导致的误判。
- **`graphics.py`**：
  - 新增 `get_page_image_rects_fast()`：用 `O(1)` 级 `page.get_image_info(hashes=False, xrefs=False)` 批量匹配 `(width, height, bpc)` 归属 `xref`，同签名冲突时以 `doc.xref_stream_raw(xref)` 压缩流长度精准消歧，仅极端歧义才逐个回退 `page.get_image_rects(xref)`；
  - 对像素总量超过 `_LARGE_IMAGE_PIXEL_LIMIT = 4_000_000`（4MP）的超大图禁止全分辨率解压，直接基于 `doc.xref_stream_raw(xref)` 计算不可变 `SHA-256`，并以 `_LARGE_IMAGE_MAX_THUMB_PX = 256` 上限进行 `clip` 自适应缩略呈像与 `dhash` 提取。
- **`ocr_qr.py`**：
  - 实现 `_split_wide_crop()`：对 `w/h > 24.0` 超宽文本行沿最小灰度墨迹字缝切分，避免截断汉字同时消除 SVTR 二次方内存膨胀；
  - 实现 `_normalize_rec_crop()` + `_run_bucketed_ocr()`：将所有识别片段规范化至固定三档纵横比桶 `(h=48, w∈{384, 768, 1152})` 并补齐至 `_OCR_REC_BATCH_NUM = 6` 的整数倍，使进程全生命周期 `text_recognizer` 仅有 3 种固定输入张量形状，彻底锁定 `OneDNN (enable_mkldnn=True)` 缓存；
  - 实现 `_merge_uncovered_boxes()`：对重叠的混合页未覆盖图像框进行几何合并，总覆盖率 `>=75%` 时自动收敛为单次整页 OCR，消除重复识别；
  - 设置 `_OCR_MAX_SIDE_PX = 1800`、`QR_RENDER_DPI = 150`（纯模板底图页跳过 QR 200 DPI 渲染）、每 8 页执行周期性 `gc.collect()`，并过滤 `<3` 字符纯非字母数字标点 OCR 幻觉（如 `'■'`）。

### 1.3 `REAL-VAL-PAIR-2026509234238988`（54p vs 56p）前后实测对比表

> **说明**：分阶段耗时取自单进程 10 阶段实测剖析；总耗时与 OS 峰值 RSS 取自 `baseline_eval.py --only-dev-val` 独立子进程采集。

| 阶段 / 指标 | Phase 0-C 基线 | Round 1 实测 | 降幅 / 提速 |
| --- | --- | --- | --- |
| `extract_old`（54 页） | `88.73s` | **`6.31s`** | **`-92.9%`（14.1x）** |
| `extract_new`（56 页） | `35.23s` | **`14.50s`** | **`-58.8%`（2.4x）** |
| `apply_ocr_and_qr`（60 页真实 OCR） | `390.95s`（峰值 `5290.6 MB`） | **`142.06s`**（`2226.1 MB`） | 耗时 **`-63.7%`** / 内存 **`-57.9%`** |
| `match_pages + 结构 diff + fusion` | `~1.6s` | **`1.66s`** | 保持高效 |
| `compare_visual`（双通道 96 DPI float32） | `82.88s` | **`33.12s`** | **`-60.0%`（2.5x）** |
| **独立子进程比对耗时（`compare_elapsed_sec`）** | `380.03s` | **`180.54s`** | **`-52.5%`**（稳居 `<300s` 红线内） |
| **独立子进程 OS 峰值 RSS（`peak_rss_mb`）** | `5435.45 MB` | **`2360.93 MB`** | **`-56.6%`（节省 `3074.52 MB`）** |
| `300s` 跑批超时风险（`exceeds_300s_budget`） | `True`（超时风险） | **`False`（安全余量 `119.46s`）** | **已解除** |

---

## 三、任务 2：P0-1 全局页面匹配（`extract.py`, `match.py`）

### 3.1 架构与算法实现

1. **5 维独立页面特征（`build_page_features` / `refresh_page_features`）**：
   - `text`：规范化 `charCount`、头部摘要 `headText` 与全页覆盖 3-gram 采样列表（快速粗排 + 精确 Dice 相似度）；
   - `anchors`：提取条款号、附表名、长数字编号、`REF-xxx`、日期、千分位金额、业务关键词及表头签名，结合文档逆文档频率（DF 过滤常见页眉页脚）生成稀有业务锚点；
   - `tableSkeleton`：各表列数、行数、`keyColumn` 与规范化表头签名；
   - `geometry`：页面宽高、纵横比、`rotation`、分栏数、图像/矢量计数与 `isBlank` 标志；
   - `visual`：复用 `DocumentSession.render_dhash(page_no, 72)` 视觉指纹，并在纯扫描/缺字页及 OCR 补全后自动刷新全部特征。
2. **全局 DP 序列对齐与非单调重排恢复（`match_pages`）**：
   - 基于多维打分 `score_page_pair()` 构建全局动态规划矩阵，统一支持 `1:1`、`1:0`（缺失 `missing`）、`0:1`（新增 `added`）、`1:2`（拆页 `split_candidate`）和 `2:1`（合页 `merge_candidate`）；大文档（`N*M > 400`）先用 3-gram + dHash 候选剪枝再全量精细打分；
   - 引入弱配/交叉配释放后的 **Stage B 锚点与视觉验证重排恢复**，准确识别乱序互换页而不被单调 DP 强锁；
   - 彻底移除空白页/纯资产页的 `i == i` 盲目按页码锁定（采用 `_asset_thumb_score` + `_asset_layout_iou` 区分插图插页与原位改图）；
   - 对高度相似交错、竞争候选分差不足的模糊页面显式输出 `relation="uncertain"`、`confident=False`、`needsReview=True`，并附带 `topCandidates` 与分维度 `featureScores` 审计信息；同时保留 `match_pages_legacy()` 以维护向后兼容。

### 3.2 `dev` / `val` 页面匹配实测效果对比

| 数据集 / 关键样本 | Phase 0-C 页面准确率 | Round 1 页面准确率 | 核心改善明细 |
| --- | --- | --- | --- |
| **`dev`（n=16）总体** | `0.9840`（`185/188`） | **`1.0000`（`188/188`）** | `1:1` 误标 `uncertain` 从 `3 -> 0` |
| **`ADV-DEV-003`**（插页错位抗扰） | `7/10`（`fp=3`, `2.30s`） | **`10/10`（`fp=0`, `0.84s`）** | 消除因插页导致的所有错配与 `3` 个衍生误报 |
| **`val`（n=13）总体** | `0.8980`（`88/98`） | **`0.9898`（`97/98`）** | 错配页面从 `10` 页降至仅 `1` 页（`-90%`） |
| **`CTL-VAL-005`**（`2:1` 合页） | `2/3`（误判 `HAS_DIFFERENCES`, `fp=2`） | **`3/3`（精确判 `NEEDS_REVIEW`, `fp=0`）** | `merge_2_to_1` 准确率从 **`0% -> 100%`** |
| **`REAL-VAL-PAIR`**（54p vs 56p） | `4/12`（漏配 P1/P2/P4/P48..50/P53..54） | **`12/12`（`100%`，`misses=[]`）** | 真实长合同跨页增删后核心页全部精准对齐 |

---

## 四、任务 3：P0-2 安全双通道视觉配准（`visual.py`）

### 4.1 双通道架构与关键机制

1. **Original + Registered 并行双通道非互斥输出**：
   - **Original Channel（`channel="original"`，`visual_shift`）**：始终基于未形变原始对齐页测量整页版式平移/缩放/倾斜位移（当版式/几何偏移超过阈值时保留版式偏移证据，不因后继图像配准而静音抹除）；
   - **Registered Channel（`channel="registered"`，`visual_content`）**：在通过几何验证的安全仿射变换后检测真实内容像素级残差，独立保留内容篡改/印章/遮挡证据。
2. **分级配准策略与 `registrationAudit` 审计记录**：
   - 自动依据页面特征选择 `strict`（纯原生数字页仅做只读像素审计、`accepted=False` 且明确记录 `fallbackReason="strict_native_digital_policy"`）、`conservative`（文本扫描页严格约束平移/旋转范围）与 `advanced`（倾斜/缩放混合扫描页允许全仿射 `_register_with_audit`）；
   - 强化门禁检验：`inlierRatio >= 0.18`、`inliers >= 10`、`quadrantCoverage >= 0.50`（防止单象限角点/二维码局部干扰欺骗全局 RANSAC 仿射）、仿射参数界限与配准后 SSIM 真实增益检查，所有结果写入 `visualPages[i]["registrationAudit"]`。
3. **正逆双向仿射几何映射与局部高对比放行**：
   - `explained_new` 屏蔽掩码经正变换矩阵 `final_mat` 凸包投影至配准后坐标系再实施屏蔽；检出残差框经逆仿射矩阵 `final_mat^{-1}` 精确回映至 `newBBoxPdf`（单测验证旋转 `3.5°` 扫描页中心定位误差 `< 6pt`）；
   - 解除原本对存在 `layout` 偏移页一刀切短路 `localized_high_contrast` 的逻辑（保留 `same_dimensions` 护栏以免跨尺寸缩放页产生误报）。

### 4.2 视觉误报与精确率改善实测

| 样本 / 指标 | Phase 0-C 基线 | Round 1 实测 | 改善说明 |
| --- | --- | --- | --- |
| **`dev` 严格精确率（`precision_strict`）** | `0.6897`（`fp=5`） | **`0.7692`（`fp=2`）** | `fp` 下降 `60%`，`recall=1.0` 无损失 |
| **`val` 严格精确率（`precision_strict`）** | `0.2581`（`fp=35`） | **`0.3019`（`fp=28`）** | `fp` 减少 `7` 个，`verdict_acc` 由 `0.6923 -> 0.7692` |
| **`ADV-VAL-001`**（扫描倾斜/篡改对抗） | `tp=3, fn=0, fp=4`（`25.24s`） | **`tp=3, fn=0, fp=2`（`19.42s`）** | 误报减半，耗时缩短 `23%` |
| **`ADV-VAL-003`**（扫描件版式干扰） | `tp=1, fn=0, fp=6`（`16.46s`） | **`tp=1, fn=0, fp=4`（`10.90s`）** | 误报减少 `33%`，耗时缩短 `34%` |
| **`ADV-VAL-002`**（多类混合对抗） | `tp=3, fn=0, fp=21`（`4.57s`） | **`tp=3, fn=0, fp=20`（`2.39s`）** | 保持全召回，耗时减半 |

> 注：`val` 中剩余 `1` 例 Fail-Closed 违规来自 `ADV-VAL-004`（预期异常、属于 **P0-5 PDF 对象级结构与字体编码完整性检验** 范畴）及 `CTL-VAL-006` / `REAL-VAL-PAIR` 的 `font_encoding_cmap` / P0-3 多源抑制问题，将在 **Round 2（P0-3 + P0-4 + P0-5）** 中一并解决。

---

## 五、测试回归与作用域合规核查

### 5.1 自动化回归测试（全部通过）

在最终业务代码定稿后运行全部 6 份测试文件，合计 **72 项测试全部通过（0 失败）**：

- [test_round1_upstream_reliability.py](file:///d:/Print-Platform/backend/tests/test_round1_upstream_reliability.py)：新增与专项测试（缓存有界/dHash 复用、>4MP 大图安全降采样、重复模板底图过滤、`get_page_image_rects_fast` 映射一致性、PaddleOCR 超宽行切分与三档固定桶 + 重叠 ROI 合并、P0-1 全部 7 类场景、P0-2 全部 4 类场景）；
- [test_pdf_compare.py](file:///d:/Print-Platform/backend/tests/test_pdf_compare.py)：原有核心引擎集成回归；
- [test_pdf_compare_metrics.py](file:///d:/Print-Platform/backend/tests/test_pdf_compare_metrics.py)：原有指标与抗误报护栏回归（含跨尺寸缩放零误报、锚点带平移零数字误报等）；
- [test_pdf_compare_and_batch_reliability.py](file:///d:/Print-Platform/backend/tests/test_pdf_compare_and_batch_reliability.py)：批处理可靠性与混合 OCR 触发契约回归；
- [test_ground_truth_foundation.py](file:///d:/Print-Platform/backend/tests/test_ground_truth_foundation.py)：Ground Truth 语料与 schema 校验；
- [test_baseline_evaluation.py](file:///d:/Print-Platform/backend/tests/test_baseline_evaluation.py)：基线快照完整性校验（在 `baseline_eval.py` 调度顺序微调后再次单独运行 **`6 passed in 0.07s`**）。

### 5.2 Round 1 修改文件清单与边界检查

- **引擎修改文件（严格限定 Round 1 作用域）**：
  - [session.py](file:///d:/Print-Platform/backend/app/services/pdf_compare/session.py)
  - [graphics.py](file:///d:/Print-Platform/backend/app/services/pdf_compare/graphics.py)
  - [extract.py](file:///d:/Print-Platform/backend/app/services/pdf_compare/extract.py)
  - [ocr_qr.py](file:///d:/Print-Platform/backend/app/services/pdf_compare/ocr_qr.py)
  - [match.py](file:///d:/Print-Platform/backend/app/services/pdf_compare/match.py)
  - [visual.py](file:///d:/Print-Platform/backend/app/services/pdf_compare/visual.py)
- **评测与测试辅助文件**：
  - [baseline_eval.py](file:///d:/Print-Platform/backend/tests/ground_truth/baseline_eval.py)（增加 `--only-dev-val` 防泄漏开关，并优化 `real_world` 子进程先于父进程 OCR 执行以消除内存争抢）
  - [test_round1_upstream_reliability.py](file:///d:/Print-Platform/backend/tests/test_round1_upstream_reliability.py)
  - [test_baseline_evaluation.py](file:///d:/Print-Platform/backend/tests/test_baseline_evaluation.py)
  - [round1_dev_val_results.json](file:///d:/Print-Platform/backend/tests/ground_truth/baseline/round1_dev_val_results.json)
- **严格隔离验证**：
  - 未修改 `fusion.py`（留待 Round 2 P0-3）、`engine.py` `_verdict`（留待 Round 2 P0-4），未新建 `objects.py`（留待 Round 2 P0-5）；
  - 未触碰工作区任何已有未提交 WIP（`semantic.py` 原 16 行 WIP、`DESIGN.md`、`src/` 前端文件等保持原样）；
  - 未新增任何第三方 Python 依赖；
  - `blind_test` 全程零运行、零读取、零输出。
