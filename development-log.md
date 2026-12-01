# 瑞智核芯•电子保单核验 — 每日开发文档（Development Log）

本文档按日期沉淀系统每日的开发内容、功能迭代、界面与交互演进、比对引擎升级、架构调整及缺陷修复记录，与 `PRODUCT.md`（产品事实）、`DESIGN.md`（前端视觉规范）及工作台「更新日志」（`/roadmap`）保持同步。

---

## 后续待跟进风险与改进提醒（Follow-up Reminders）

> 以下事项为本轮 PDF 对比架构与批量可靠性深度审计后保留的非阻断潜在风险与演进建议，已同步录入工作台「更新日志 → 后续待办提醒」视图，供后续阶段按优先级核销：

| 编号 | 类别 | 待跟进事项与风险背景 | 建议触发时机 | 建议落地路径 |
|---|---|---|---|---|
| **REM-01** | 数据库迁移 | **内网连通后执行本地 SQLite 历史数据迁入 MySQL 核验**：当前配置已切至内网 MySQL（`10.10.40.207:3306/ppf`），本地 `.data/print_platform.db` 中的历史台账、白名单、设置与审计记录需在内网可达时同步。 | 接入内网环境首次启动前 | 运行 `backend\.venv\Scripts\python.exe scripts/migrate_sqlite_to_mysql.py`（支持 `--dry-run` 预览，幂等 `merge` 十二张业务表），并在跑批负载下观察连接池指标。 |
| **REM-02** | 性能演进 | **60–128 页非同源大保单只读提取并行化与二维码候选区裁剪加速**：同字节多页保单已降至 `0.49s`，但两侧存在真实差异的 60–128 页复杂保单仍需逐页全量提取与整页 `200 DPI` 条码扫描（约 `30–65s`）。 | 批量日常百页差异件占比升高时 | ① 在 `ocr_qr.py` 先检测方形定位图案，仅对候选局部 ROI 执行 `zxing-cpp` 解码；② 将 `extract.py` 无状态只读页特征提取按页分片并行化。 |
| **REM-03** | 比对精度 | **单边表格结构退化时的行级细粒度差异对齐回退**：当一侧 PDF 有完整网格线而另一侧退化为无框纯文本行时，当前输出整表缺失/新增（`high` 风险，不漏报），但尚未下钻到具体变更单元格。 | 遇到跨平台无框线退化表格需精确定位单行金额时 | 在 `tables.py` 单边表格未配对分支中，按保单年度或行首锚点提取对侧文本行做行级序列对齐与数值细粒度高亮。 |
| **REM-04** | 集群扩容 | **多实例横向扩容场景下演进外部任务队列（Celery / RQ）**：当前单机已落地 `ProcessPoolExecutor` 子进程隔离 + 超时硬强杀 + `max_tasks_per_child=8` 内存回收 + MySQL `GET_LOCK` 跨实例触发锁；若日均规模扩至万份级多机集群，需跨机器分发单合同任务。 | 部署节点 ≥ 2 台且日均跑批达万份级时 | 直接复用已解耦的 `backend/app/services/batch_worker.py:run_policy_bundle_in_subprocess` 顶层入口挂载至 Celery / RQ + Redis Worker 集群，无需重写核验逻辑。 |
| **REM-05** | 治理与协议 | **多险种回归基线库及 PyMuPDF 协议边界跟踪**：沉淀按险种模板维度的回归趋势；同时若未来产品由内部自用转为对外商业分发，需评估 `PyMuPDF`（AGPL-3.0）替换为 `pypdfium2` 原生流提取方案。 | 多险种扩面或对外商业化前 | 见 `/analytics`、`backend/app/services/analytics.py` 与 `PDF_COMPARISON_ARCHITECTURE_REASSESSMENT.md`。 |

---

## 2026-11-30（周一）

### 界面与交互
- **对比验证（`/`）升级为三栏语义对比工作台**（`已完成` · 模块：对比验证 · 登记人：研发团队）
  - 概述：在不破坏后端 API 契约、`X-Admin-Token`、`audit_logs`、画布缩放公式与上传文件遮罩的前提下，将原「双屏 PDF + 下方逐页检查器」重构为「左基准 PDF | 中候选 PDF | 右差异清单」三栏语义工作台；工作态移除顶部扇形卡，全页贯彻单一主操作原则，并同步更新 `DESIGN.md`。
  - 具体改动：
    - 页头改为无外框单行：左侧源云明体「双版电子保单核验」+ 实时裁定 / 终验引擎徽标与合同号；右侧未核对时仅「全部页核对」为纯蓝主按钮，「本页核对」为次级；核对完成后两者降为 `.wb-btn-secondary`，「归档至验收台账」升为唯一主按钮；删除页内重复核对按钮
    - `ThreeWayUploadPanel.tsx` 双态自适应：未上传 / 单边展开直角双栏拖拽区（保留 `h-2` 进度条与绝对定位 `<input type="file">`）；双版就绪自动收拢为紧凑文件条（文件名 / 页数 / 大小，页数差居中警示），可随时「更换 / 展开上传区」
    - 4 格 KPI 摘要带：最终裁定（副标「全页版式/内容裁定」）、全页差异统计（可滚动至工作台）、核心字段一致率（副标「核心字段口径」，可滚动至矩阵）、终验引擎与耗时（`Xm Ys` 中性降权）
    - `RealPdfDualViewer.tsx` 重写为三栏工作台（`.wb-bench`：`1fr | 22px | 1fr | 22px | 340px`，`<1024px` 自动折叠）：顶栏 `GlassRadioGroup`（双屏并排 | 热力叠加）、页码步进与上一/下一差异页、独立「同步缩放 / 同步滚动」开关；左右栏独立缩放工具条与聚焦态边框；右栏 340px 差异清单含搜索、分类快筛、全局「高亮差异」开关、Old/New 上下对照 Diff 卡片、行内 `QuickExemptControl`，以及 BBox ↔ 卡片双向定位脉冲
    - 核心字段对照矩阵保留归档前勾选、行点击定位画布、行内快捷豁免与 `GlassRadioGroup` 快筛；底部终端审计条回显最近操作并以次级玻璃按钮打开既有 `z-50` `AuditLogsModal`
    - 完整保留：单边 `local_ocr_preview`、热力叠加、快捷豁免、操作审计、画布 `(compact ? 1.15 : 1.35) * (zoom / 100)` 与 `ContractViewer` `transform: scale(...)` 契约；`PageElementsInspector` 组件文件保留（导出 `AiPageAuditState`），工作态不再挂载；主模块严格 `border-radius: 0` + L 型建筑刻度，禁止编号英文装饰眉标
  - 涉及路径：`src/App.tsx`, `src/components/RealPdfDualViewer.tsx`, `src/components/ThreeWayUploadPanel.tsx`, `src/index.css`, `DESIGN.md`

### 缺陷修复
- **对比验证 PDF 画布并发 `render()` 冲突修复**（`已完成` · 模块：对比验证 / PDF 画布 · 登记人：研发团队）
  - 概述：修复翻页、缩放或组件重绘时，同一张 HTMLCanvas 上多次叠加 `pdf.js page.render()` 抛出 `Cannot use the same canvas during multiple render() operations` 的问题；缩放与画布尺寸公式保持不变。
  - 具体改动：
    - `pdfBrowser.ts` 的 `renderPdfPageToCanvas` 按 canvas 串行：新绘制先取消上一笔 `RenderTask`，等其释放 `#canvasInUse` 后再调用下一次 `render()`；支持可选 `AbortSignal`，并导出 `isPdfRenderCancelled` 识别取消态
    - `RealPdfDualViewer.tsx` 的 `PdfCanvasView` 在 effect 清理时通过 `AbortController` 取消进行中的绘制，被取消的渲染不再写入错误态
  - 涉及路径：`src/utils/pdfBrowser.ts`, `src/components/RealPdfDualViewer.tsx`

---

## 2026-11-29（周日）

### 界面与交互
- **全站统一三段式单行顶栏、导航字体强化与账号姓名映射**（`已完成` · 模块：工作台壳层 / 导航与身份 · 登记人：研发团队）
  - 概述：将原先独立占位的品牌大标题移入固定顶栏左列，与 5 项主导航和右侧工号芯片合并为单一水平顶栏，提升首屏空间利用率与导航层级识别度，并完善工号姓名展示。
  - 具体改动：
    - `App.tsx`、`DirectoryPrimitives.tsx`、`src/index.css` 新增 `.wb-topbar` 固定顶栏（`fixed top-0 inset-x-0 z-40`、`max-w-[1440px]`）：桌面端（`≥ 1024px`）采用 `grid-cols-[1fr_auto_1fr] items-center h-16`，左列紧凑品牌锁区 `.wb-topbar-brand`（Logo 视觉高约 `26px` + `16px` 竖线 + 汇文明朝体 `18px` 不换行，点击返回 `/`），中列保持方案 01 悬空发丝轨道与蓝光游标，右列常驻 `OperatorIdentityBar`（`embedded` 模式、`h-10`）；静息态完全透明、向下滚动超 `24px` 平滑切换轻透磨砂玻璃底；`< 1024px` 自动折为紧凑两行（上行品牌+工号、下行 5 列等分导航）确保 `390px` 零裁切；正文顶部移除独立品牌行并将 `<main>` 上内边距收紧为 `pt-28 lg:pt-24`
    - 顶部主导航 `.wb-nav-tab` 升级为源云明体（`--font-serif`）`16px / 500`（激活态 `600`）+ `0.06em` 字距、高 `44px`，与无衬线正文及按钮形成清晰视觉区分
    - `OperatorIdentityBar.tsx` 新增工号姓名映射（`17018690 → Lyn`），登录后工号下方直接展示对应姓名
  - 涉及路径：`src/App.tsx`, `src/components/DirectoryPrimitives.tsx`, `src/components/OperatorIdentityBar.tsx`, `src/index.css`, `DESIGN.md`

- **验收台账（`/verification-records`）系统级 UI/UX 重构**（`已完成` · 模块：验收台账 / 质量分析 · 登记人：研发团队）
  - 概述：在不改变后端 API 契约、权限校验与 `/analytics`、`/contracts` 路由兼容的前提下，全面重构验收台账 4 大模块，消除多组准星框扎堆与 0% 进度条误导显示，并统一次级玻璃按钮体系。
  - 具体改动：
    - `AcceptanceAnalyticsSection.tsx` 与 `VerificationRecordsPanel.tsx` 将「操作审计」「前往批量任务」「展开/收起深度分析」统一更换为微倒角高通透次级玻璃按钮 `.wb-btn-secondary`（展开态新增 `.wb-btn-secondary.is-active` 轻品牌蓝激活态 + `180deg` Chevron），并清理验收台账页所有大小标题前置图标符号
    - 4 格 KPI 摘要带新增激活态顶部 `2px` 品牌蓝联动指示条（`.wb-kpi-cell.is-active`），第 4 格取消嵌套白底小盒改用 `1px` 竖向发丝线并排呈现「严重 / 轻微」数值；修复双轨 `0%` 进度条误导性蓝色短块，严格渲染纯空轨道；深度分析区接入 `.wb-collapse-panel` CSS Grid 平滑展开
    - 主工作区重构为「方案 03 主视图准星切换（核验明细 | 归档文件）+ 轻量 `.wb-seg` 回收站开关 + 单行搜索与 4 枚带前缀标签玻璃下拉框（`.wb-filter-select-wrap`：来源 / 风险等级 / 核验结论 / 终验引擎）+ 动态重置筛选按钮」；明细列表升级为 `.wb-ledger-grid-row` CSS Grid 6 列严格对齐，表头内置全选/半选复选框与「导出图文 ZIP / 导出离线 HTML」，保留 `local_ocr_preview` 警告、行内平滑展开 `历史(N)`、软删除/恢复及 `z-50` 详情弹窗与 `z-[60]` 灯箱
  - 涉及路径：`src/components/VerificationRecordsPanel.tsx`, `src/components/AcceptanceAnalyticsSection.tsx`, `src/index.css`, `DESIGN.md`

- **系统设置（`/settings`）系统级 UI/UX 重构**（`已完成` · 模块：系统设置 · 登记人：研发团队）
  - 概述：在严守安全底线（不暴露服务端环境变量密钥、不提供本地原件 TTL 清理）与后端契约不变的前提下，重构系统设置 4 大分区与全局脏状态保存交互。
  - 具体改动：
    - `WorkbenchSettingsPanel.tsx` 与 `src/index.css` 新增底部常驻直角切割玻璃脏状态保存条（`.wb-settings-savebar`，实时对比服务端快照统计变更项、提供「放弃更改」一键还原与 `Ctrl+S / ⌘+S` 快捷保存）
    - 「默认关注字段」重构为 2×2 发丝线语义网格（基础单证 / 人名与证件 / 险种与保费 / 银行与受益人）+ 纯文本搜索 + 快捷预设与至少保留 1 项保护；新增严格无对勾符号的 `.wb-field-chip`（已选实线蓝框浅蓝底、未选虚线透明底）
    - 「批量任务」精简为定时开关联动与下次自动触发时刻预览；「容差与忽略白名单」改为已生效规则前置 + 按需展开新增表单 + 两步确认防误删；「告警与推送」增加关闭态视觉降噪、`.wb-input-with-action` SMTP 密码明暗文显隐、「待配对积压阈值」与「值班收件人」同行水平并排、邮箱校验标签及 `.wb-collapse-inner` 安全留白防裁切
  - 涉及路径：`src/components/WorkbenchSettingsPanel.tsx`, `src/index.css`, `DESIGN.md`

---

## 2026-11-28（周六）

### 界面与交互
- **全站建筑级切割玻璃（Cut-Glass）、三层光学景深网格与纵向舒展工作台重构**（`已完成` · 模块：全局设计系统 / 对比验证 / 批量任务 · 登记人：研发团队）
  - 概述：确立「建筑级高通透切割玻璃 × 严格直角主模块 × 局部微倒角控件」视觉体系，引入三层光学景深虚实网格衬底，并完成对比验证主页面与批量任务页面的系统级重构，全站清除编号大写英文装饰眉标并同步更新 `DESIGN.md`。
  - 具体改动：
    - `src/index.css` 与 `DirectoryPrimitives.tsx` 新增 `OpticalDepthBackdrop` 三层光学景深折射衬底（冷白柔光底 + 2 处弥散蓝光斑 + `2%` 噪点 + `80px` 清晰焦点十字准星网格 + `blur(3.2px)` 失焦散景网格）；所有主模块强制 `border-radius: 0` + `135deg` 高通透切割玻璃 + 四角 `8×8px` `1px` 品牌蓝 L 型建筑刻度线，仅局部按钮/输入框/徽章/浮层保留 `2px–4px` 微倒角
    - 顶部主导航升级为方案 01 无外框悬空发丝轨道 + Uiverse `june7011/kind-donkey-56`（MIT）纯蓝弹性光束游标；`GlassRadioGroup` 升级为方案 03 无外框四角 `7×7px` 纯蓝准星聚焦框并支持垂直轨道（`orientation="vertical"`）；新增无底框下划线右滑箭头 `CtaArrowButton`（Uiverse `alexmaracinaru/empty-moose-12` MIT）
    - 对比验证主页面（`/`）重构为纵向 5 大模块（无外框实时结论页头、单层发丝双栏上传面板、4 格核验遥测摘要带、带垂直页码索引轨的双屏 PDF 画布、独立直角逐页要素检查器与 4 列核心字段矩阵及底部 `Geist Mono` 终端审计条）；批量任务页（`/batch-jobs`）重构为 4 大直角模块并明确「源 PDF 原位只读、结果写入青云 `pdf-verify/`」契约提示
  - 涉及路径：`DESIGN.md`, `src/index.css`, `src/App.tsx`, `src/components/DirectoryPrimitives.tsx`, `src/components/CtaArrowButton.tsx`, `src/components/GlassRadioGroup.tsx`, `src/components/ThreeWayUploadPanel.tsx`, `src/components/RealPdfDualViewer.tsx`, `src/components/PageElementsInspector.tsx`, `src/components/BatchJobsPanel.tsx`, `src/components/StudioAnalytics.tsx`, `src/components/LoginPage.tsx`, `src/components/MethodologyGuide.tsx`, `src/components/AuditLogsModal.tsx`

### 规划中
- **多险种回归基线库与模板版本对比**（`规划中` · 模块：验收台账 · 登记人：研发团队）
  - 概述：规划按险种模板维度沉淀历史回归基线，支持新旧模板迭代前后的差异回归率横向对照。
  - 具体改动：
    - 按险种与模板号聚合近 30 天回归通过率与高频退化字段
    - 支持导出版本发布前签核报告并关联历史复测轮次
  - 涉及路径：`/analytics`, `backend/app/services/analytics.py`

---

## 2026-11-27（周五）

### 功能迭代
- **登录与账号身份精简及系统设置「告警与推送」平滑折叠交互**（`已完成` · 模块：登录门禁 / 系统设置 · 登记人：研发团队）
  - 概述：删除登录页与顶栏账号菜单中的「复核人姓名」及选填工号输入项，保持后端会话认证契约不变；同时为系统设置「告警与推送」区块增加默认展开的平滑折叠能力。
  - 具体改动：
    - `LoginPage.tsx` 仅保留「工号」与「密码」双字段及统一认证入口；`OperatorIdentityBar.tsx` 移除姓名/工号编辑框，保留当前工号角色展示、访问口令配置与退出登录；`api.ts` 与 `App.tsx` 清理默认复核人姓名冗余依赖
    - `WorkbenchSettingsPanel.tsx` 与 `src/index.css` 新增 `.wb-collapse-panel`（CSS Grid `0fr -> 1fr` 过渡并兼容 `prefers-reduced-motion`），点击「告警与推送」页头按钮可平滑收起/展开，收起态保留 `Bell` 玻璃图标、说明及自动告警状态、收件人数、最近发送结果徽章
    - `RoadmapPanel.tsx` 与 `roadmap.py` 支持服务端持久化记录与前端内置里程碑种子按 ID 自动合并补齐，确保新增交付日志无需等待手工录库即可实时呈现
  - 涉及路径：`src/components/LoginPage.tsx`, `src/components/OperatorIdentityBar.tsx`, `src/utils/api.ts`, `src/App.tsx`, `src/components/WorkbenchSettingsPanel.tsx`, `src/components/RoadmapPanel.tsx`, `backend/app/services/roadmap.py`

### 架构调整
- **切换默认主数据库至 MySQL 并落地独立子进程池（ProcessPoolExecutor）批量隔离架构**（`已完成` · 模块：数据库底座 / 批量任务 · 登记人：研发团队）
  - 概述：按架构升级决策将系统默认主库全面切换至 MySQL 8.0+（`utf8mb4`），并将批量单合同核验由进程内线程池迁移至 `ProcessPoolExecutor` 独立子进程池，补齐单合同卡死硬终止、子进程内存定额回收与历史数据迁移工具。
  - 具体改动：
    - `backend/app/core/config.py`、`.env.example`、`deploy/env.example`、`deploy/docker-compose.yml`（由 PostgreSQL 替换为 `mysql:8.0` 并挂载 `docs/mysql-schema.sql`）、`deploy/Dockerfile.backend`、`start.ps1`、`start.sh`、`scripts/doctor.py` 统一将 `mysql+pymysql` 设为默认主库，并将 `pymysql` 与 `cryptography` 纳入核心依赖
    - `backend/app/main.py` 新增 `_ensure_mysql_database_exists()` 启动自动建库（`utf8mb4_unicode_ci`）及 MySQL 连接池参数（`pool_pre_ping=True`、`pool_size=10`、`max_overflow=20`、`pool_recycle=1800`）
    - 新增 `scripts/migrate_sqlite_to_mysql.py`：支持 `--dry-run` 预览与十二张核心业务表外键安全顺序幂等 `merge` 迁入 MySQL
    - 新增 `backend/app/services/batch_worker.py` 与 `DiskS3Storage`，重构 `batch_runner.py`：默认采用 `ProcessPoolExecutor`（`spawn` 上下文，`max_tasks_per_child=8` 自动回收 PyMuPDF/OpenCV/OCR 内存池，子进程紧凑连接池防连接风暴）；单合同超过 `BATCH_ITEM_TIMEOUT_SECONDS` 时直接 `proc.kill()` 强杀卡死子进程、将 `work/` 归档至 `failed/`、无损重排同池未超时合同并重建进程池继续完成剩余批次；MySQL 下叠加 `GET_LOCK` 跨实例分布式触发互斥锁
  - 涉及路径：`backend/app/core/config.py`, `backend/app/main.py`, `backend/app/services/batch_worker.py`, `backend/app/services/batch_runner.py`, `backend/app/services/s3_client.py`, `scripts/migrate_sqlite_to_mysql.py`, `deploy/docker-compose.yml`, `.env.example`, `start.ps1`, `start.sh`, `scripts/doctor.py`

### 比对引擎
- **PDF 对比引擎与多合同并发跑批深度审计及全链路修复**（`已完成` · 模块：PDF 引擎 / 批量任务 · 登记人：研发团队）
  - 概述：基于 `oldContracts/` 真实 60–128 页保险合同完成端到端实测与代码级审计，针对已证实的误报、漏报、性能退化与并发锁缺陷逐一修复并通过 120+ 项自动化回归验证。
  - 具体改动：
    - **零宽细线误报清零**：修复 `graphics.py` 对 0 宽/0 高水平垂直矢量细线（hairline）IoU 计算恒为 0 的缺陷，12 页真实保单重存误报由 `174` 条降至 `0` 条
    - **图文混排三层漏报修复**：修复 `extract.py` 原生字数 `>=120` 即跳过大面积未覆盖图片页混合 OCR 的门控缺陷；升级 `graphics.py` 嵌入图为 `128×128` 缩略图 + `8×8` 分块峰值差校验；在 `visual.py` 增加同尺寸未位移页 `9×9` 高斯局部高对比度残差检测，精准检出大白页嵌入扫描图内的局部金额篡改（`100,000 -> 500,000`）
    - **表格对齐与跨页续表屏蔽加固**：修复 `tables.py` 单列改名即退化为整列位置硬比的问题，并在跨页续表中完整收集所有续表页坐标框供视觉残差屏蔽
    - **大幅性能优化**：`engine.py` 新增多页同字节快检路径（60 页合同耗时 `57.87s -> 0.49s`）；`session.py` 新增同 `xref` 嵌入图像解码缓存（消除 128 页合同 2,224 次重复解码）与 `200 DPI -> 96 DPI` 渲染缓存降采样复用；`visual.py` 像素一致页跳过 ORB+ECC 配准（12 页视觉耗时 `17.25s -> 0.14s`）
    - **批量全链路可靠性修复**：`batch_pipeline.py` 在耗时计算前立即提交事务并补齐锁重试；`batch_verify.py` 修复双侧未载明可选核心字段（如 `PrtNo`）误判 `BOTH_DIFF` 导致真实合同自身比对 60% 误败的问题；`s3_client.py` 自动排除嵌套在新件前缀下的旧件子前缀（`pdf/old/`）；补齐运行中取消实时查库与 `work/` 文件回滚、同前缀 `409` 防重入、明细与台账差异计数去重对齐，以及服务重启 `pdf_compare_tasks` 孤儿任务回收
  - 涉及路径：`backend/app/services/pdf_compare/session.py`, `backend/app/services/pdf_compare/extract.py`, `backend/app/services/pdf_compare/graphics.py`, `backend/app/services/pdf_compare/tables.py`, `backend/app/services/pdf_compare/visual.py`, `backend/app/services/pdf_compare/fusion.py`, `backend/app/services/pdf_compare/engine.py`, `backend/app/services/batch_pipeline.py`, `backend/app/services/batch_verify.py`, `backend/app/services/batch_audit.py`, `backend/app/services/pdf_compare_store.py`, `backend/tests/test_pdf_compare_and_batch_reliability.py`, `PDF_COMPARISON_ARCHITECTURE_REASSESSMENT.md`, `docs/architecture.md`

### 界面与交互
- **全局高通透玻璃拟态（Glassmorphism）视觉升级与水平滑块单选组件全站统一**（`已完成` · 模块：全局设计系统 / 全部前端页面 · 登记人：研发团队）
  - 概述：基于 `DESIGN.md` 冷白纯蓝与六字体规范完成全站高通透玻璃拟态重构，并将基于 Uiverse `june7011/kind-donkey-56`（MIT）适配的高通透水平滑块单选组件 `GlassRadioGroup` 扩展至全站所有单选筛选与视图切换场景。
  - 具体改动：
    - 大幅降低 `src/index.css` 四级玻璃表面不透明度（主面板 `0.36->0.22`、子卡片/KPI `0.30->0.18`、凹陷玻璃井 `0.24->0.14`、玻璃按钮 `0.42->0.24`、悬浮顶栏 `0.44->0.28`、弹窗 `0.72->0.58`、登录卡 `0.34->0.20`、输入框 `0.34`、首屏扇形卡 `0.44->0.26`），增强 `80px` 品牌蓝网格（`11.5%` / `0.28` 蒙版）透景感，清理各业务组件高不透明实色底块并补齐 `@supports not (backdrop-filter)` 优雅降级
    - 新增并完善 `src/components/GlassRadioGroup.tsx`（保留原生 `<input type="radio">` 键盘可访问性、`ResizeObserver` 动态项宽对齐、底部 `2px` 品牌蓝发光 `.wb-glider` 及 `cubic-bezier(0.22, 1.08, 0.36, 1)` 无邻格越界过渡，支持 `disabled`、`fullWidth`、`tall`、`numeric`）
    - 全站接入验收台账（7 处）、批量任务、双屏比对工具栏与页码筛选、逐页要素检查器、快速白名单豁免、操作审计弹窗、系统设置与更新日志；同步更新 `DESIGN.md`
  - 涉及路径：`DESIGN.md`, `src/index.css`, `src/components/GlassRadioGroup.tsx`, `src/components/DirectoryPrimitives.tsx`, `src/components/VerificationRecordsPanel.tsx`, `src/components/AcceptanceAnalyticsSection.tsx`, `src/components/BatchJobsPanel.tsx`, `src/components/RealPdfDualViewer.tsx`, `src/components/PageElementsInspector.tsx`, `src/components/QuickExemptControl.tsx`, `src/components/AuditLogsModal.tsx`, `src/components/WorkbenchSettingsPanel.tsx`, `src/components/MethodologyGuide.tsx`, `src/components/RoadmapPanel.tsx`

- **批量任务执行底座状态透出与更新日志「后续待办提醒」切换**（`已完成` · 模块：批量任务 / 更新日志 · 登记人：研发团队）
  - 概述：同步更新前后端健康检查与页面展示，让运维与质检人员直观查看当前主数据库类型、子进程隔离并发配置，并在工作台随时查阅后续待办风险提醒。
  - 具体改动：
    - `/api/v1/health` 与 `/api/v1/batch/health` 暴露 `databaseDialect`、`workerMode`、`concurrency`、`itemTimeoutSeconds`、`maxTasksPerChild`
    - `BatchJobsPanel.tsx` 在调度与执行底座栏新增 `主库 · MySQL` 与 `独立子进程池 · N 并发 · Ts 超时隔离` 状态徽章
    - `RoadmapPanel.tsx`、`RoadmapFileTree.tsx`、`roadmap.py` 与 `roadmapSeed.ts` 修复增量种子幂等补齐逻辑，并新增 `已交付变更 | 后续待办提醒` 分段切换，同步更新 `DESIGN.md`
  - 涉及路径：`src/components/BatchJobsPanel.tsx`, `src/types/batch.ts`, `src/components/RoadmapPanel.tsx`, `src/components/RoadmapFileTree.tsx`, `src/data/roadmapSeed.ts`, `backend/app/services/roadmap.py`, `backend/app/api/v1/batch.py`, `backend/app/api/v1/health.py`, `DESIGN.md`

---

## 2026-11-26（周四）

### 界面与交互
- **参考 Kobra Systems 与 Nucleo Glass 完成全站审美升级与 UI/UX 优化**（`已完成` · 模块：全局设计系统 / 全部前端页面 · 登记人：研发团队）
  - 概述：在不改变既有业务逻辑、API 契约及冷白纯蓝六字体体系的前提下，重构全局四级光学玻璃层次、磨砂玻璃图标原语、字号行高与空间留白，覆盖全站所有页面、弹窗与移动端响应式断点。
  - 具体改动：
    - 升级 `src/index.css` 四级校准磨砂表面、发丝外环、顶部 `1px` 镜面内高光与多段漫反射阴影；新增 `GlassIconBadge`（`.wb-glass-icon`）四层光学图标容器
    - 清零全站活跃组件 `< 12px` 极小字号，正文放大至 `15.5px / 1.72`，元信息 `13.5px / 1.62`，主内容柱扩至 `1220px`，下拉框统一自定义垂直居中箭头，修复 SPA 切页回顶与 `ScrollReveal` 超高面板显隐
    - 完成登录页、上传面板、双屏预览与逐页要素检查器、核心字段矩阵、快捷白名单浮层、批量任务、验收台账与深度分析、系统设置、操作审计弹窗、实施指南及更新日志全量视觉对齐并完整记录至 `DESIGN.md`
  - 涉及路径：`DESIGN.md`, `src/index.css`, `src/App.tsx`, `src/components/DirectoryPrimitives.tsx`, `src/components/OperatorIdentityBar.tsx`, `src/components/LoginPage.tsx`, `src/components/ThreeWayUploadPanel.tsx`, `src/components/RealPdfDualViewer.tsx`, `src/components/PageElementsInspector.tsx`, `src/components/QuickExemptControl.tsx`, `src/components/VerificationRecordsPanel.tsx`, `src/components/AcceptanceAnalyticsSection.tsx`, `src/components/BatchJobsPanel.tsx`, `src/components/WorkbenchSettingsPanel.tsx`, `src/components/AuditLogsModal.tsx`, `src/components/MethodologyGuide.tsx`, `src/components/RoadmapPanel.tsx`

### 功能迭代
- **合同文件并入验收台账并收敛主导航**（`已完成` · 模块：验收台账 / 工作台壳层 · 登记人：研发团队）
  - 概述：下线独立「合同文件」页，将归档 PDF 溯源并入验收台账主工作区；`/contracts` 兼容重定向至台账「归档文件」视图。
  - 具体改动：
    - 台账新增 `核验明细 | 归档文件` 分段；核验明细行内展示双端文件摘要；归档文件为宽表并共用详情抽屉
    - 主导航移除「合同文件」；扇形卡「保单合同」改跳归档文件，「上传」改跳对比验证上传区
  - 涉及路径：`src/components/VerificationRecordsPanel.tsx`, `src/App.tsx`, `src/workbenchRoutes.ts`, `PRODUCT.md`

- **P1/P2/P3 值班告警邮件分级推送落地**（`已完成` · 模块：批量任务 / 值班告警 · 登记人：研发团队）
  - 概述：按已批准方案实现恢复通知、WAITING_PAIR 超阈、任务中断与终验失败等分级邮件，并写入审计与设置项。
  - 具体改动：
    - P1 恢复通知、P2 `WAITING_PAIR` 达到阈值 10 与 `INTERRUPTED`、P3 `lastResult`/终验失败联动 `ALERT_EMAIL`
    - `workbench_settings` 与审计日志贯通告警事件；补齐邮件相关单测
  - 涉及路径：`backend/app/services/alert_notify.py`, `backend/app/services/workbench_settings.py`, `backend/app/services/batch_audit.py`, `backend/tests/test_alert_email.py`

- **整合 PPf-modify 并隐藏实施指南菜单入口**（`已完成` · 模块：工作台壳层 · 登记人：研发团队）
  - 概述：以 PPf-modify 同名文件为准合入路线图/验收分析等能力，删除旧验收看板面板；`/guides` 代码保留但不在主导航展示。
  - 具体改动：
    - 覆盖合入 11 个关键前后端文件并修复引用
    - 主导航隐藏「实施指南」，保留路由与页面实现
  - 涉及路径：`src/components/AcceptanceAnalyticsSection.tsx`, `src/components/RoadmapPanel.tsx`, `src/App.tsx`, `src/workbenchRoutes.ts`

### 比对引擎
- **AI Base model_scene 调用链加固**（`已完成` · 模块：AI 终验 / 视觉识别 · 登记人：研发团队）
  - 概述：在正式配置密钥前先修调用契约：域名校验、正文裁剪、图片参数与失败重试，避免空参泄漏与误触未配置场景。
  - 具体改动：
    - `configured()` 校验域名与凭证；文章正文裁剪；`IMAGE_PARAM` 空值兜底为 `pageImage`
    - vision / semantic / final_verify 路径统一重试与内容组装；补齐 model_scene 单测
  - 涉及路径：`backend/app/services/model_scene.py`, `backend/app/services/vision.py`, `backend/app/services/final_verify.py`, `backend/app/services/pdf_compare/semantic.py`, `backend/tests/test_model_scene.py`

- **批量任务差异自动归因与厂商整改单导出**（`进行中` · 模块：批量任务 · 登记人：研发团队）
  - 概述：正在将高频缺陷字段与模板定位规则联动，自动按外采模板归类生成限期整改清单。
  - 具体改动：
    - 聚合批量跑批中的同源版式错位与 XPath 映射缺陷
    - 一键打包带坐标截图的供应商定责清单
  - 涉及路径：`/batch-jobs`, `backend/app/services/batch_pipeline.py`

### 架构调整
- **青云对象存储路径、健康探测与入口脚本加固**（`已完成` · 模块：批量任务 / 运维入口 · 登记人：研发团队）
  - 概述：新合同根目录改为 `pdf/`，兼容旧本地 `/tmp/pdf` 扁平扫描；补齐 endpoint 与缺配字段探测；启动脚本自动回收占用的 8001。
  - 具体改动：
    - `s3_layout` / `config` 切换至 `pdf/`，保留 `/tmp/pdf` 旧件扫描；endpoint 规范化为 `https`
    - health / doctor 暴露 `s3_config_gaps`（如缺 `S3_BUCKET`）；`start.ps1` / `start.sh` / `start.bat` 先释放占用端口再拉起
  - 涉及路径：`backend/app/services/s3_layout.py`, `backend/app/services/s3_client.py`, `backend/app/core/config.py`, `backend/app/api/v1/batch.py`, `scripts/doctor.py`, `start.ps1`, `start.sh`, `start.bat`

- **批量核对全链路加固与文档/Schema 对齐**（`已完成` · 模块：批量任务 · 登记人：研发团队）
  - 概述：全面审查批量扫描→配对→比对→台账→告警衔接，修复取消/续跑/异步与看板口径问题，并补齐生产 DDL 缺口。
  - 具体改动：
    - 前端跑批/续跑支持 `async`；取消在开跑前与下载后中止未完成合同；续跑优先沿用任务旧件来源快照，并支持「含跳过项」
    - 验收看板「待续跑」排除 `CANCELLED`，新增 `cancelledJobs`；`GET /batch/jobs/{id}` 返回 items；health 校验本地旧合同目录
    - 批量页定时改为只读并跳转设置；异常合同筛选走服务端 `issuesOnly`；报告链接改用 `apiUrl`
    - `docs/mysql-schema.sql` 补齐 `roadmap_entries`；更新 `batch-s3-layout.md` 双端旧件约定
  - 涉及路径：`backend/app/services/batch_runner.py`, `backend/app/services/batch_pipeline.py`, `backend/app/api/v1/batch.py`, `backend/app/services/analytics.py`, `src/components/BatchJobsPanel.tsx`, `docs/mysql-schema.sql`, `docs/batch-s3-layout.md`

### 界面与交互
- **登录壁纸、导航层级与对象存储对外文案收敛**（`已完成` · 模块：登录门禁 / 工作台壳层 · 登记人：研发团队）
  - 概述：更换登录壁纸并居中标题；主导航下移并加大字号；用户可见文案退役「S3」，统一为「青云对象存储」（环境变量键名保留）。
  - 具体改动：
    - 更新 `RUI_wallpaper.jpg`；登录卡标题居中、去除返回、直立 or 分隔并上调一级字号
    - 顶栏导航下移与字号加大；设置/台账/文档/路线图种子中对外「S3」改写为对象存储表述
  - 涉及路径：`src/components/LoginPage.tsx`, `src/App.tsx`, `public/assets/RUI_wallpaper.jpg`, `DESIGN.md`, `PRODUCT.md`, `src/components/WorkbenchSettingsPanel.tsx`

- **术语收敛为「打印服务商」并精修更新日志字体**（`已完成` · 模块：比对工作台 / 更新日志 · 登记人：研发团队）
  - 概述：全站将「打印服务提供商」统一为「打印服务商」，并同步修正后端遗留「旧平台/新平台」对外文案；更新日志日期改衬线、相对时间改无衬线正体并略增间距。
  - 具体改动：
    - UI、API 备注、文档、roadmap 种子与导出报告统一术语
    - `.wb-filetree-date` 使用 `--font-serif-en`，`.wb-filetree-relative-date` 使用 `--font-sans` 正体，间距调至 `0.875rem`
  - 涉及路径：`src/index.css`, `DESIGN.md`, `PRODUCT.md`, `src/utils/pdfReconciler.ts`, `backend/app/services/batch_verify.py`, `src/components/RoadmapFileTree.tsx`

---

## 2026-11-25（周三）

### 功能迭代
- **合并偏差清单与验收看板为统一「验收台账」**（`已完成` · 模块：验收台账 · 登记人：研发团队）
  - 概述：按方案 A 合并原「偏差清单」与「验收看板」为单一「验收台账」视图（`/verification-records`），主导航收敛为 7 项并保留 `/analytics` 兼容别名。
  - 具体改动：
    - 顶栏统一「最新合同口径（去重）/ 全部流水」与「近 7 天 / 近 30 天 / 全部」联动驱动上方统计与下方台账明细
    - 保留 4 张放行 KPI 卡、双轨健康摘要条与可折叠深度分析区（双轨 4 格风险矩阵、终验引擎占比、Top 8 高频缺陷分轨排行、每日双轨通过率趋势、`batch_jobs` 配对汇总）
    - 完整保留归档抽屉、回收站、多轮复测对比、缺陷截图灯箱、快捷白名单豁免及图文 ZIP / 离线 HTML 批量导出
  - 涉及路径：`/verification-records`, `src/components/VerificationRecordsPanel.tsx`, `src/components/AcceptanceAnalyticsSection.tsx`, `src/workbenchRoutes.ts`

- **新增开发路线图与每日变更日志页**（`已完成` · 模块：工作台壳层 · 登记人：研发团队）
  - 概述：在工作台主导航新增「路线图」页面（`/roadmap`），以纯树形目录结构按日逐级展示系统历次更改与后续迭代规划。
  - 具体改动：
    - 新增 `roadmap_entries` 数据表与 `/api/v1/roadmap-entries` 接口及内置演进记录兜底
    - 采用无图标纯连接线多层级文件树展示每日变更（日期 → 变更分类 → 变更条目 → 具体改动与涉及路径）
    - 新增本 Markdown 开发文档 `development-log.md` 同步沉淀每日研发进展
  - 涉及路径：`/roadmap`, `src/components/RoadmapPanel.tsx`, `src/components/RoadmapFileTree.tsx`, `backend/app/api/v1/roadmap.py`, `development-log.md`

### 界面与交互
- **统一业务术语、品牌命名与设置项精简**（`已完成` · 模块：比对工作台 · 登记人：研发团队）
  - 概述：全站将「旧平台 / 新平台」统一规范为「打印服务商 / 打印平台」，品牌名定为「瑞智核芯•电子保单核验」，并精简界面冗余元素。
  - 具体改动：
    - 统一核心字段矩阵、上传区、台账与文档中的双端术语与品牌锁区间距
    - 原件画面预览标题与双屏画布合并为单块玻璃卡片，要素页去除冗余识别引擎说明
    - 设置页移除本地保单原件 TTL 清理配置分区及相关前端状态
  - 涉及路径：`src/components/ThreeWayUploadPanel.tsx`, `src/components/RealPdfDualViewer.tsx`, `src/components/WorkbenchSettingsPanel.tsx`

- **高通透单层光学玻璃体系与上传解析进度条**（`已完成` · 模块：设计系统 · 登记人：研发团队）
  - 概述：重构全局玻璃拟态表面，退役嵌套双框，升级 80px 径向蒙版光学网格背景，并为双端 PDF 上传增加实时解析进度反馈。
  - 具体改动：
    - 建立面板 25% / 子卡片 20% / 按钮 30% 无描边高通透玻璃层级与顶部内高光
    - 背景网格升级为 80px 多层径向蒙版，页脚移除水印并收敛主内容呼吸节奏
    - 打印服务商与打印平台 PDF 上传槽新增无描边玻璃进度条，绑定读取与逐页解析百分比
  - 涉及路径：`src/index.css`, `DESIGN.md`, `src/components/ThreeWayUploadPanel.tsx`

### 架构调整
- **全屏壁纸登录门禁与 RESTful 资源路径改造**（`已完成` · 模块：认证与治理 · 登记人：研发团队）
  - 概述：默认入口收敛至 `/login` 会话门禁，采用瑞众主题全屏壁纸与居中玻璃登录卡片，并将业务视图与 API 统一为资源路径。
  - 具体改动：
    - 未登录访问业务路径自动重定向至 `/login`，接口返回 401 时清除会话并回退登录页
    - 登录页重构为 `RUI_wallpaper` 全屏壁纸 + 居中 25% 通透玻璃卡，支持统一认证与工号密码
    - 工作台路由切换为 `/`、`/contracts`、`/verification-records`、`/analytics`、`/batch-jobs` 等资源路径
  - 涉及路径：`src/components/LoginPage.tsx`, `src/workbenchRoutes.ts`, `backend/app/api/v1/auth.py`

---

## 2026-11-24（周二）

### 功能迭代
- **双轨验收看板上线与台账一键下钻**（`已完成` · 模块：验收看板 · 登记人：研发团队）
  - 概述：新增 `/analytics`「验收看板」视图，分轨道核算手工上传与批量对象存储的通过率、风险等级与高频缺陷字段，并支持点击指标直达偏差清单。
  - 具体改动：
    - 新增 `GET /api/v1/analytics/overview`，支持最新合同去重口径与近 7/30 天/全部历史切换
    - 左右 1:1 对照呈现手工上传轨道与批量对象存储轨道通过率进度条、终验引擎占比与最近动态
    - Top 8 高频缺陷字段与每日双轨趋势支持点击一键下钻并预填偏差清单筛选条件
  - 涉及路径：`backend/app/api/v1/analytics.py`, `backend/app/services/analytics.py`

- **误报白名单、缺陷截图固化与多轮复测对比**（`已完成` · 模块：偏差清单 · 登记人：研发团队）
  - 概述：围绕上线验收痛点落地字段/区域容差白名单、缺陷现场局部截图持久化、多轮复测演化对比及批量中断断点续跑。
  - 具体改动：
    - 新增 `ignore_rules` 字段与归一化坐标区域白名单，支持就地快捷豁免并折叠留痕审计
    - 自动裁剪固化缺陷局部截图至 `.data/evidence`，支持台账放大灯箱与带图 ZIP / 离线 HTML 导出
    - 台账新增上线质量评估概览条、同合同多轮复测对比（已复测关闭 / 仍未修复 / 本轮新增）
    - 批量任务支持旧合同本地目录 / 青云对象存储双模配置、跨批补齐配对与失败断点续跑
  - 涉及路径：`src/components/QuickExemptControl.tsx`, `src/components/VerificationRecordsPanel.tsx`, `backend/app/services/ignore_rules.py`, `backend/app/services/evidence_crop.py`

- **值班邮件告警推送与四字体视觉基线确立**（`已完成` · 模块：批量任务 · 登记人：研发团队）
  - 概述：实现批量失败、致命阻断与定时调度异常的 SMTP 邮件告警通道，并确立「汇文明朝体 + 思源宋体 + 思源黑体 + Inter」四字体排版体系。
  - 具体改动：
    - `workbench_settings` 扩展 `alerts_json` 配置，支持 STARTTLS、多值班收件人与测试邮件发送
    - 告警发送失败与批处理主流程隔离，避免网络异常阻断批量任务结算
    - 确立冷白纯蓝四字体规范与 `StudioAnalytics` 零依赖 SVG 趋势图表组件
  - 涉及路径：`backend/app/services/alert_notify.py`, `src/components/StudioAnalytics.tsx`, `src/components/WorkbenchSettingsPanel.tsx`

### 架构调整
- **合规治理加固：操作审计日志、回收站与终验引擎标识**（`已完成` · 模块：认证与治理 · 登记人：研发团队）
  - 概述：补齐台账软删除回收站与恢复、全链路操作审计日志弹窗，并显式标注每份记录的终验引擎来源（AI 终验 / 规则降级 / 本地 OCR 预览）。
  - 具体改动：
    - 新增 `audit_logs` 审计表与 `AuditLogsModal` 查看器，记录归档、编辑、删改、导出与跑批动作
    - 台账支持软删除进入回收站与一键恢复，并对 `local_ocr_preview` 展示琥珀风险提示横幅
    - 引入 `OperatorIdentityBar` 维护复核人姓名/工号并随 `X-Operator-Name` 请求头上报
  - 涉及路径：`src/components/AuditLogsModal.tsx`, `src/components/OperatorIdentityBar.tsx`, `backend/app/api/v1/governance.py`

---

## 2026-11-20（周五）

### 架构调整
- **批量任务全链路审计与中断自愈体系重构**（`已完成` · 模块：批量任务 · 登记人：研发团队）
  - 概述：重构批量任务持久化链路：任务在扫描前落库，每份合同独立事务提交，新增执行事件与字段差异表，服务重启自动标识中断任务。
  - 具体改动：
    - 新增 `batch_job_events` 与 `batch_job_findings` 表，实现任务→合同→字段三级差异溯源
    - 缺侧未配对合同保留为 `SKIPPED` 待补齐态，不再静默消失
    - 服务重启时自动将遗留 `RUNNING` 任务置为 `INTERRUPTED`，避免误判成功
  - 涉及路径：`backend/app/services/batch_audit.py`, `backend/app/services/batch_runner.py`, `src/components/BatchJobsPanel.tsx`

---

## 2026-11-19（周四）

### 比对引擎
- **PDF 深度比对引擎 Phases 3–5 交付**（`已完成` · 模块：PDF 引擎 · 登记人：研发团队）
  - 概述：补齐矢量图元与嵌入图片比对、ECC 配准视觉热力图、扫描页 OCR 与二维码解码能力，并建立标注语料库精确率/召回率评测。
  - 具体改动：
    - 实现 `graphics.py` 矢量绘图与图片几何特征提取和差异比对
    - 实现 `visual.py` 渲染配准、SSIM 前后指标计算与差异热力图接口
    - 实现 `ocr_qr.py` 无矢量文字页 OCR 补充与二维码内容解码，建立语料库自动化回归测试
  - 涉及路径：`backend/app/services/pdf_compare/graphics.py`, `backend/app/services/pdf_compare/visual.py`, `backend/app/services/pdf_compare/ocr_qr.py`

---

## 2026-11-17（周二）

### 架构调整
- **青云对象存储批量验证流水线与 MySQL 持久化支持**（`已完成` · 模块：批量任务 · 登记人：研发团队）
  - 概述：新增服务端青云对象存储批量拉取、并发比对与定时调度能力，支持 SQLite 本地与 MySQL 生产双模式平滑切换。
  - 具体改动：
    - 建立 `batch_jobs` / `batch_job_items` 任务表与 `incoming/processing/done/failed` 对象生命周期
    - 集成 APScheduler 每日定时跑批与进程内并发控制
    - 支持通过 `DATABASE_URL` 切换生产 MySQL（PyMySQL）持久化
  - 涉及路径：`backend/app/services/s3_client.py`, `backend/app/services/batch_scheduler.py`, `backend/app/api/v1/batch.py`

---

## 2026-11-16（周一）

### 功能迭代
- **初始化电子保单核验工作台与核心数据表**（`已完成` · 模块：比对工作台 · 登记人：研发团队）
  - 概述：完成 FastAPI + React/Vite 全栈骨架、Alembic 初始迁移（验证记录与认证会话表）及双版本 PDF 浏览器预览与核心字段比对原型。
  - 具体改动：
    - 创建 `verification_records`、`users`、`sessions` 初始数据库表结构与迁移脚本
    - 落地浏览器端 PDF 双屏渲染、核心字段抽取对账矩阵与验证台账归档能力
  - 涉及路径：`backend/alembic/versions/20261116_0001_verification_records.py`, `backend/alembic/versions/20261116_0002_users_and_sessions.py`, `src/App.tsx`
