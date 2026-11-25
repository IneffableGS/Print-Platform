# 架构与运行方式

已确认的边界：

- 前端是现有 React 应用。PDF 预览、双屏和可选的本地 OCR 留在浏览器。
- 新旧平台 PDF 的预检、页面匹配、文本/表格/矢量/图片/视觉/OCR/二维码差异在 API 进程里计算，结果写入数据库表 `pdf_compare_tasks`，原件和热力图写在 `.data/pdf-compare/{任务号}/`。
- 本平台聚焦新旧双版本 PDF 核对（单边预核对 `SINGLE_PDF` / 双版本比对 `DUAL_PDF`）、验证台账与 S3 批量任务，**不涉及 XML 三方对比**。浏览器不再把写死坐标的页面要素差异当成 PDF 结论。
- 后端是 `backend/` 里的一个 FastAPI 进程，前缀 `/api/v1`。
- 默认本地主库是嵌入式 **SQLite**（`.data/print_platform.db`）。生产推荐 **MySQL**（`mysql+pymysql://...`）；仍可通过 `DATABASE_URL` 切到 PostgreSQL。应用启动在 `lifespan` 中自动执行幂等建表与字段补齐（兼容 SQLite 与 MySQL 方言，`schema_migrate.py`），生产完整 DDL 见 `docs/mysql-schema.sql`。
- 手工：服务端归档复核人确认过的快照（经 `/api/v1/pdf-compare` 或本地字段快照归档），同时自动按 BBox 裁剪旧/新 PDF 局部对比图固化至独立证据目录 `.data/evidence/{record_id}/`（WebP/PNG，与原件 TTL 清理隔离），并持久化 `verify_engine`（`ai_final` / `rule_fallback` / `local_ocr_preview`）、`round_no` 与 `previous_record_id`（同合同保留全部历史轮次并提供 `GET /api/v1/verification-records/{id}/round-diff` 与 `POST /api/v1/records/export` 图文 ZIP/HTML 导出）；当仅走本地 OCR 预览时前端与明细明确提示「仅本地 OCR 预览，不作为双版本一致结论」。
- 批量：API 扫描青云新合同 `ppf/new/{yyyy}/{MM}/{dd}/{HH}/`，旧合同支持双模来源（`LOCAL_DIR` 本地 `oldContracts/` 或 `S3_PREFIX` 青云 `OLD_S3_PREFIX`）。**新旧合同都必须有，不读取 XML**。缺单跳过项标为 `pairing_state=WAITING_PAIR`，下一轮定时/手动 `POST /api/v1/batch/jobs` 自动跨日补齐重配并标记 `REPAIRED`；针对中断/失败任务支持 `POST /api/v1/batch/jobs/{id}/runs`（跳过已成功合同）。新合同与 S3 旧合同归档至对象存储 `print-verify/work|done|failed/`；本地旧合同移入 `oldContracts/done|failed/`。规则核对 + 白名单过滤 + **核心字段 AI 终验**后写台账与批量截图固化。
- 误报治理（差异白名单）：`ignore_rules` 表（`GET/POST/PATCH/DELETE /api/v1/ignore-rules`）在不改动 `/api/v1/pdf-compare` 核心算法的前提下，支持全局/模板前缀绑定的字段级豁免与页码+归一化区域容差豁免，命中后标为 `exempted`（前端折叠留存审计，不计入 `FAIL`/阻断指标）。
- 验收看板与分轨聚合统计：`GET /api/v1/analytics/overview`（支持 `days` 时间窗口与 `dedup_by_contract` 最新合同去重/全部流水口径切换）在排除已软删除记录（`deleted_at IS NULL`）后，以兼容 SQLite 与 MySQL 的统一聚合逻辑返回全局汇总（`overall`）、手工与批量 S3 分轨道明细（`by_source.manual` / `by_source.batch`，含通过率、风险等级四分桶与终验引擎占比）、高频缺陷字段排行 Top 8（`top_defect_fields`）、按日趋势（`trends`）及批量任务与配对自愈汇总（`batch_summary`）。
- 手工保存台账前调用 `POST /api/v1/pdf/final-verifications`（自动带入 `ignore_rules` 过滤与可选关注字段）。默认关注字段、批量定时、旧合同源模式/前缀、告警通道与本地原件保留天数（`file_retention_days`）写在表 `workbench_settings`，接口 `GET/PUT /api/v1/workbench-settings`。
- 登录是默认入口：页面 `/login`，会话接口 `POST /api/v1/sessions`、`GET /api/v1/sessions/current`、`DELETE /api/v1/sessions/current`。未登录不能进入业务路由；接口 `401`（`admin_token_required` 除外）由前端清会话并回到 `/login`。`/auth/login` 与 `/auth/me` 仍是别名。顶部栏在登录后维护复核人姓名/工号（`localStorage` + 请求头 `X-Operator-Name`）。服务端 `ADMIN_ACCESS_TOKEN` 继续校验写/删/调参/清理/白名单接口（`X-Admin-Token` / `Bearer`）。关键操作写入 `audit_logs`（`GET /api/v1/audit-logs`、`POST /api/v1/audit-logs`）；台账删除改为软删除（`deleted_at` / `deleted_by`），支持回收站查询与 `POST /api/v1/verification-records/{id}/restorations` 恢复。
- 本地敏感 PDF 原件 TTL 自动清理：工作台每天凌晨 `03:30 Asia/Shanghai`（及手动触发 `POST /api/v1/system/file-cleanups`、`GET /api/v1/system/status`）清理超过 `file_retention_days`（默认 `7` 天，`0` 为关闭）的 `.data/pdf-compare/`、`oldContracts/{done,failed}/`、`batch-tmp/` 本地文件；清理严格排除 `.data/evidence/` 截图目录与数据库已归档台账。
- 保单原件和识别用的页面图不入库；归档记录保存文件名与字段快照。视觉识别密钥、青云 S3 密钥与 `ADMIN_ACCESS_TOKEN` 仅从 FastAPI 环境变量读取。
- 生产/单机模式：构建前端到 `dist/` 后，由 API 进程托管静态页与接口。
- 开发模式：Vite 把 `/api` 转到 `http://127.0.0.1:8001`。

## 双版本 PDF 比对

`POST /api/v1/pdf-compare/tasks` 接收 `old_pdf` 与 `new_pdf`。服务提取原生文字、表格、矢量、图片，按页面特征配对后比较；无原生文字的页用 PaddleOCR 补充（RapidOCR 仍在依赖中但当前不调用）；页面渲染后算配准前/后 SSIM 与热力图；二维码用 zxing-cpp 解码。结论只有四种：一致、存在异常、需复核、无法判定。

已落地的边界：

- 一致只表示已核对范围内没有实质差异（文本/表格/矢量/图片/视觉/OCR/二维码覆盖为 verified 或 not_present/not_needed）。
- 解析失败或覆盖不足时结论是无法判定，不会当成一致。
- 视觉比较同时保留配准前和配准后指标；配准不会单独取消版式偏移。热力图在 `GET /api/v1/pdf-compare/tasks/{id}/heatmaps/{name}`。
- 表格按保单年度对齐；仅行序/列序变化记为版式差异。
- OCR 不是唯一依据；有原生文字时仍以原生层为准。
- 人工确认或驳回只写回复核标记，不改写机器结论。
- 验收样本与 Precision/Recall：`backend/tests/test_pdf_compare_metrics.py`。

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/api/v1/pdf-compare/tasks` | multipart：`old_pdf`、`new_pdf`。同步跑完并返回任务 |
| GET | `/api/v1/pdf-compare/tasks` | 最近任务摘要 |
| GET | `/api/v1/pdf-compare/tasks/{id}` | 任务、预检、页面配对、差异和坐标 |
| GET | `/api/v1/pdf-compare/tasks/{id}/heatmaps/{name}` | 配准前/后热力图 PNG |
| GET | `/api/v1/pdf-compare/tasks/{id}/report` | 结构化报告 |
| PATCH | `/api/v1/pdf-compare/tasks/{id}/diffs/{diffId}` | body：`status` 为 `unreviewed` / `confirmed` / `rejected`，可选 `note` |

依赖在 API 主依赖里：`pymupdf`（1.x）、`pdfplumber`、`rapidfuzz`、`opencv-python-headless`、`zxing-cpp`。PaddleOCR、PaddlePaddle 和 RapidOCR 在可选扩展 `ocr`；扩展未装上时服务仍能启动，扫描页不补文字。RapidOCR 当前不调用。不调用外部大模型。启动诊断写在 `.data/diagnostics/latest.txt`。

## 推荐启动

仓库根目录：

```bat
start.bat
```

或：

```bash
./start.sh
```

- 打开 `http://127.0.0.1:8001`
- 健康检查：`GET /api/v1/health`
- 接口文档：`/docs`

## AI 基座

对接瑞博士场景接口：先 `POST MODEL_TOKEN_URL`（`clientKey` / `clientSec` / `autoFlush: true`）取 token，再 `POST MODEL_BASE_URL/{domainCode}`（Header：`token`、`appId`）。

共用：`MODEL_BASE_URL`（须以 `/api/domain/call/` 结尾）、`MODEL_TOKEN_URL`、`MODEL_APP_ID`、`MODEL_CLIENT_KEY`、`MODEL_CLIENT_SEC`。默认回落：`MODEL_DOMAIN`、`MODEL_VERSION`。

三个工作台按钮对应三个场景（可分别覆盖 domain/version）：

| 按钮 | 场景 task | 环境变量 | 接口 |
|---|---|---|---|
| 本页 AI 识别 | `recognize` | `MODEL_DOMAIN_RECOGNIZE` / `MODEL_VERSION_RECOGNIZE` | `POST /api/v1/pdf/recognize-page` |
| 本页 AI 语义核对 | `audit` | `MODEL_DOMAIN_AUDIT` / `MODEL_VERSION_AUDIT` | `POST /api/v1/pdf/compare-page` |
| 一键核对 | `one_click` | `MODEL_DOMAIN_ONE_CLICK` / `MODEL_VERSION_ONE_CLICK` | `POST /api/v1/pdf/one-click-page` |

- 识别 / 一键核对：浏览器渲页图后传 `pageImage`（可用 `MODEL_IMAGE_PARAM` 改名），不上传 PDF 文件。
- 语义核对：只传结构化文本（`articleContent`），不传图。
- `promptParams` 的 key 必须与场景提示词里 `{paramname}` 一致；场景角色默认「用户」。
- 失败直接返回错误，不回退外部大模型。

模型只通过 AI 基座调用 GLM-5.3-Flash。不调用公有云或其他外部大模型。未单独配置 `MODEL_*` 时使用内置基座地址。终验在基座不可用时降级为规则，不改走外部模型。

## 批量验证

目录约定见 `docs/batch-s3-layout.md`。MySQL 建表见 `docs/mysql-schema.sql`。

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/api/v1/batch/run` | 手动触发；body 可选 `{ "prefix": "ppf/new/2026/11/18/" }`，只影响新合同扫描日 |
| GET | `/api/v1/batch/jobs` | 任务列表 |
| GET | `/api/v1/batch/jobs/{id}` | 任务详情含 items |
| GET | `/api/v1/batch/health` | 青云是否配置、本地旧合同目录、调度开关、最近调度时间 |

环境变量：`S3_*`、`OLD_CONTRACT_DIR`（默认仓库 `old-contracts/`）、`BATCH_SCHEDULE_ENABLED`、`BATCH_CRON`（默认 `0 8 * * *`）、`BATCH_TIMEZONE=Asia/Shanghai`、`BATCH_CONCURRENCY`。本地默认关闭调度。

可选依赖：`pip install -e ".[dev,mysql,s3,batch,pdf,ocr]"`。Linux 启动脚本默认安装 `dev,s3,batch,pdf`，再单独尝试 `ocr`。

## 本机测试

```bash
cd backend
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev,s3,batch,pdf,ocr]"
.venv\Scripts\python -m pytest
```

测试默认使用内存 SQLite + Fake S3，不需要启动数据库或对象存储。
