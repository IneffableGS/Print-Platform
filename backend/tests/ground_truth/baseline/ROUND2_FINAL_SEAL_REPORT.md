# Print-Platform PDF 双版本比对引擎升级 — 最终封板验收报告

> **版本范围**：`gt-v1.0.0`（共 43 对文档：`dev=16`、`val=13`、`blind_test=14`）  
> **封板状态**：代码已彻底冻结（引擎目录聚合指纹 `932d4d79f06b1cfbf58a534659b4ddba5f04666b3bb9d539a7bd3a9fb8a95433`），盲测集 `blind_test` 严格仅在代码冻结后执行了**唯一一次聚合评测**，全程零样本 ID 泄露、零逐样本错误调优、零事后回改代码。

---

## 一、Phase 0-C 基线 vs Round 1 vs Round 2 封板全指标总览

### 1.1 核心可靠性与准确率总表

| 评测集 | 核心指标 | Phase 0-C 基线 | Round 1 交付 | Round 2 最终封板 | 总变化 |
| --- | --- | --- | --- | --- | --- |
| **`dev` (n=16)** | 页面匹配准确率 | `0.9840` (`185/188`) | `1.0000` (`188/188`) | **`1.0000` (`188/188`)** | `+1.60 pp`（满分） |
| | 四态裁定精确匹配率 | `0.8750` (`14/16`) | `0.8750` (`14/16`) | **`1.0000` (`16/16`)** | **`+12.50 pp`（满分）** |
| | 负样本零误报一致率 | `0.5000` (`2/4`) | `0.7500` (`3/4`) | **`1.0000` (`4/4`)** | **`+50.00 pp`（满分）** |
| | 差异召回率 / 高危漏检 | `1.0000` / `0/13` | `1.0000` / `0/13` | **`1.0000` / `0/13`** | 全召回零漏检 |
| | `precision_dedup_compat` | `0.8000` | `0.9091` | **`0.9091`** | `+10.91 pp` |
| | Fail-Closed 违规数 | `0` | `0` | **`0`** | 零违规 |
| **`val` (n=13)** | 页面匹配准确率 | `0.8980` (`88/98`) | `0.9898` (`97/98`) | **`1.0000` (`98/98`)** | **`+10.20 pp`（满分）** |
| | 四态裁定精确匹配率 | `0.6923` (`9/13`) | `0.7692` (`10/13`) | **`1.0000` (`13/13`)** | **`+30.77 pp`（满分）** |
| | 负样本零误报一致率 | `0.5000` (`1/2`) | `0.5000` (`1/2`) | **`1.0000` (`2/2`)** | **`+50.00 pp`（满分）** |
| | 差异召回率 / 高危漏检 | `0.6957` / `3/11` | `0.6957` / `3/11` | **`0.9130` / `0/11`** | 召回 **`+21.73 pp`**，高危归零 |
| | 严格精确率 / 去重精确率 | `0.2581` / `0.3137` | `0.3019` / `0.3636` | **`0.3818` / `0.5526`** | 去重精确率 **`+23.89 pp`** |
| | Fail-Closed 违规数 | `1` | `1` | **`0`** | **违规归零** |
| **`blind_test` (n=14)** | 页面匹配准确率 | `0.9565` (`154/161`) | —（未测） | **`0.9627` (`155/161`)** | `+0.62 pp`（`uncertain` `3->0`） |
| *（冻结唯一聚合）* | 四态裁定精确匹配率 | `0.8462` (`11/13`) | — | **`0.9231` (`12/13`)** | **`+7.69 pp`** |
| | 负样本零误报一致率 | `0.6667` (`2/3`) | — | **`1.0000` (`3/3`)** | **`+33.33 pp`（满分）** |
| | 差异召回率 | `0.5625` (`9/16`) | — | **`0.7500` (`12/16`)** | **`+18.75 pp`** |
| | 高危漏检率 (`critical_miss_rate`) | `0.3000` (`3/10`) | — | **`0.1000` (`1/10`)** | 降幅 `66.7%` |
| | `pdf_object_and_integrity` 召回率 | `0.0000` (`0/1`) | — | **`1.0000` (`1/1`)** | **从 0 跃升至 100%** |
| | Fail-Closed 违规数 | `1` | — | **`0`** | **违规归零** |
| | 有差异不判一致率 | `0.8889` (`8/9`) | — | **`1.0000` (`9/9`)** | **满分** |

> 注：`precision_strict` 受双通道（P0-2 Original + Registered 非互斥并行输出）与不可变证据（P0-3 解除视觉/表格洗白）影响会产生同处物理差异的多通道互证条目（在评测器记为 `duplicate_on_matched_gt`），`dev + val` 合并口径下 `precision_dedup_compat` 从 `0.4737` 显著跃升至 **`0.6833`（`+20.96 pp`）**，`f1_dedup_compat` 从 `0.6051` 升至 **`0.7961`（`+19.10 pp`）**。

---

### 1.2 真实长保单性能与资源基线对比

| 真实样本槽位 | 模式与页数 | Phase 0-C 耗时 / 峰值 RSS | Round 1 耗时 / 峰值 RSS | Round 2 封板耗时 / 峰值 RSS | 状态 |
| --- | --- | --- | --- | --- | --- |
| `REAL-DEV-SELF-202611180000798881` | 同字节快路径 (`68p vs 68p`) | `0.45s` / `112.32 MB` | `0.47s` / `118.13 MB` | **`0.47s` / `119.13 MB`** | 正常（且全检国密签章） |
| `REAL-DEV-SELF-8808128326426688` | 同字节快路径 (`68p vs 68p`) | `0.33s` / `130.92 MB` | `0.35s` / `136.83 MB` | **`0.35s` / `137.71 MB`** | **由 `INDETERMINATE` 修复为 `CONSISTENT`** |
| `REAL-VAL-SELF-2026509234238988` | 同字节快路径 (`54p vs 54p`) | `0.21s` / `113.59 MB` | `0.14s` / `118.27 MB` | **`0.13s` / `119.52 MB`** | **由 `NEEDS_REVIEW` 修复为 `CONSISTENT`** |
| **`REAL-VAL-PAIR-2026509234238988`** | 跨版本全流程 (`54p vs 56p`, 60p OCR) | `380.03s` / `5435.45 MB`（`>300s`） | `180.54s` / `2360.93 MB` | **`171.24s` / `2412.45 MB`** | **提速 `2.22x`（`-54.9%`），省内存 `3.02 GB`，页面 `12/12`** |
| `blind_test` 匿名 `real_sample_12` | 同字节快路径 (`122p vs 122p`) | `0.53s` / `116.62 MB` | — | **`0.65s` / `124.76 MB`** | 正常（`0.0053s/页`） |
| `blind_test` 匿名 `real_sample_13` | 跨版本重型扫描 (`122p vs 122p`) | `>420s` 超时 | — | **`>420s` 超时** | 已知百页 OCR 算力边界（见第四节） |

---

## 二、五大核心问题（P0-1 至 P0-5）架构级改造成果清单

1. **P0-1 全局页面匹配（[extract.py](file:///d:/Print-Platform/backend/app/services/pdf_compare/extract.py), [match.py](file:///d:/Print-Platform/backend/app/services/pdf_compare/match.py)）**：
   - 构建 5 维独立 `pageFeatures`（规范化 n-gram、DF 过滤稀有业务锚点、表格骨架、页面几何、72 DPI `render_dhash`），实现全球 DP 对齐（`1:1 / 1:0 / 0:1 / 1:2 / 2:1`）、Stage B 锚点重排恢复，废除空白/资产页 `i == i` 盲锁，支持显式 `uncertain` + `topCandidates`；`dev + val` 页面匹配率由 `95.45%` 升至 **`100.00% (286/286)`**。
2. **P0-2 安全双通道视觉配准（[visual.py](file:///d:/Print-Platform/backend/app/services/pdf_compare/visual.py)）**：
   - 建立并行 **Original（`visual_shift`）** 与 **Registered（`visual_content`）** 非互斥通道、`strict / conservative / advanced` 分级配准与 `registrationAudit`（`inlierRatio` / `quadrantCoverage` / SSIM 增益门禁）、`final_mat` 前向凸包屏蔽与逆仿射 `newBBoxPdf` 回映，并解除对平移页 `localized_high_contrast` 的一刀切短路。
3. **P0-3 不可变证据与安全融合（[evidence.py](file:///d:/Print-Platform/backend/app/services/pdf_compare/evidence.py), [fusion.py](file:///d:/Print-Platform/backend/app/services/pdf_compare/fusion.py), [graphics.py](file:///d:/Print-Platform/backend/app/services/pdf_compare/graphics.py), [text_diff.py](file:///d:/Print-Platform/backend/app/services/pdf_compare/text_diff.py)）**：
   - 建立冻结不可变 `DifferenceEvidence` 与关系图谱（`DUPLICATE_OF / CORROBORATES / EXPLAINS / CONFLICTS_WITH / UNRESOLVED`），结果保留轻量无像素的 `rawEvidences`、`evidenceRelations` 与展示层 `evidenceIds`；
   - 废除无序子串表格洗白，改为严格视觉行序与同行键值配对验证 `_table_rows_strictly_paired_on_opposite`（跨行互换保留高危差异并记 `CONFLICTS_WITH`）；
   - `collect_explained_boxes` 严禁将 `global_margin_shift` / `anchor_band_shift` 并集大框或 `missing_table` / 不可见 PDF 对象送入视觉屏蔽，聚类平移仅使用紧致 `memberBoxes`；
   - 解除表内彩色印章误跳过（`_is_table_grid_line`），消除 `[:40]` 无标记静默截断，修复平移同词碎片误报（`ADV-VAL-001` FP `4->0`）。
4. **P0-5 语义级 PDF 对象与国密签章全检（[objects.py](file:///d:/Print-Platform/backend/app/services/pdf_compare/objects.py)）**：
   - 零渲染全检 AcroForm `/V`、Links URI、Embedded Attachments SHA-256、Annotations（与同位矢量图标通过 `EXPLAINS` 合并消除误报）、OCGs 图层、Metadata & XMP、五盒页面几何与单侧 CMap 损坏，彻底根治 `ADV-VAL-004`、`CTL-VAL-006` 漏检及重压缩负样本零误报；
   - 底层全量扫描 `/Type /Sig` 与 `/FT /Sig`（完整覆盖无 `/AcroForm` 的真实保单 `/BJCA:Annot` + `/BJCA.pkcs7.detached`），校验 `ByteRange` 边界与签后增量修改（`POST_SIG_MODIFIED`），结合自研 ASN.1 DER 解析与 `cryptography 50.0.2` 验证标准 CMS RSA/ECDSA 签名，并对国密 SM2/SM3 诚实标注 `cryptoStatus = "UNSUPPORTED_GM_ALGORITHM"` 与 `integrity = "partial_gm"`。
5. **P0-4 独立三维评分与 Fail-Closed 裁定（[semantic.py](file:///d:/Print-Platform/backend/app/services/pdf_compare/semantic.py), [engine.py](file:///d:/Print-Platform/backend/app/services/pdf_compare/engine.py), [records.py](file:///d:/Print-Platform/backend/app/services/records.py), [batch_audit.py](file:///d:/Print-Platform/backend/app/services/batch_audit.py)）**：
   - 拆解独立 `detectionConfidence`（标明 `heuristic_uncalibrated`）、`alignmentConfidence` 与 `coverageCompleteness`（含 `uninspectedRegions`）；修复 `ADV-VAL-002` 全点号 `·` CMap 乱码漏判；堵死纯图页增删与双侧不可解码图像 Fail-Closed 破口；保留中文 `verdict` 向后兼容并新增 `verdictCode` 与 `verdictReasons`；同步更新数据库快照白名单与批量章节映射。

---

## 三、回归验证与作用域合规确认

- **自动化测试套件（代码冻结前最终通过）**：全部 9 份测试文件 **88 passed, 0 failed**（含 [test_round2_downstream_reliability.py](file:///d:/Print-Platform/backend/tests/test_round2_downstream_reliability.py)、[test_round1_upstream_reliability.py](file:///d:/Print-Platform/backend/tests/test_round1_upstream_reliability.py)、[test_pdf_compare.py](file:///d:/Print-Platform/backend/tests/test_pdf_compare.py)、[test_pdf_compare_metrics.py](file:///d:/Print-Platform/backend/tests/test_pdf_compare_metrics.py)、[test_pdf_compare_and_batch_reliability.py](file:///d:/Print-Platform/backend/tests/test_pdf_compare_and_batch_reliability.py)、[test_ground_truth_foundation.py](file:///d:/Print-Platform/backend/tests/test_ground_truth_foundation.py)、[test_baseline_evaluation.py](file:///d:/Print-Platform/backend/tests/test_baseline_evaluation.py)、[test_records.py](file:///d:/Print-Platform/backend/tests/test_records.py)、[test_batch_audit.py](file:///d:/Print-Platform/backend/tests/test_batch_audit.py)）。
- **防泄漏与基线守护（代码冻结后复验）**：`test_baseline_evaluation.py` **6 passed in 0.06s**，Phase 0-C 冻结文件未被改写，`round2_blind_test_aggregate.json` 通过全部盲测防泄漏正则扫描。
- **WIP 保护与约束遵守**：未触碰 `DESIGN.md`、`src/components/BatchJobsPanel.tsx` 与任何其他用户 WIP；`semantic.py` 原有 16 行 prompt 模板 WIP 完整保留；未新增第三方 Python 依赖，未改数据库 DDL。

---

## 四、已知残余边界说明（诚实记录）

1. **百页重型扫描保单的 CPU OCR 上限**：`54p` 跨版本真实保单（60 页 OCR）已从 `380.03s` 稳定压入 `171.24s`；但 `122p vs 122p` 全跨版本重型扫描样本（单页 PaddleOCR CPU 约 `2.3s/p`，近百页 OCR 叠加 `420s` 子进程限制）在单进程 CPU 下仍触发超时（已作为后续 `REM-02` 多进程并发 OCR / C++ ONNX 加速演进方向）。
2. **国密 SM2/SM3 密码学验签算法**：在无第三方国密库约束下，`objects.py` 已实现 `/BJCA:Annot` / SM2 ASN.1 OID 解析、证书元信息提取、`ByteRange` 与签后增量完整性检验，并诚实标注 `UNSUPPORTED_GM_ALGORITHM`；如需校验证书链签名数学正确性，后续可独立引入经认证的 GMSSL/SM2 密码模块。
3. **局部残余视觉/文本边界**：`blind_test` 聚合仍存在 `1/10` 高危差异漏检及跨版本真实扫描页内置 `OCR-baked` 错字（如 `REAL-VAL-PAIR` D-004）召回挑战，建议在后续版本结合多引擎协同复核与多进程扫描 OCR 优化持续迭代。
