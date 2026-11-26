# 批量验证（S3）+ MySQL 改造设计

**状态：** 目录约定已改。现行规则见 `docs/batch-s3-layout.md`：新合同在青云，旧合同在本地 `old-contracts/`，批量不核对 XML，新旧合同都必须有。下文是 2026-11-17 的旧稿。  
**日期：** 2026-11-17  
**决策：** 方案 A — 服务端编排批量；浏览器保留手工单份验证；数据库切 MySQL。

## 1. 目标与成功标准

### 目标

1. **手工验证**继续可用：浏览器上传 XML / 旧 PDF / 新 PDF → 对比验证 → 保存偏差清单。
2. **批量验证**：从上游 S3 按约定目录取数，支持每天 **08:00** 自动跑，也支持手动触发。
3. **数据库**默认改为 **MySQL**；测试仍可用 SQLite 内存库。

### 成功标准

- 08:00（可配置）扫描 `inbound/`，对每个**新旧 PDF 齐套**的合同号产出一条验证台账记录。
- 手工模式零回归：现有上传 / 双屏 / 一键核对 / 偏差清单行为不变。
- 批量任务可查询进度与失败原因；成功/失败对象在 S3 上归档到 `done/` / `failed/`。
- `DATABASE_URL` 指向 MySQL 时可完成建表、读写验证记录与批量表。

### 非目标（一期不做）

- 不把 PDF/XML 永久写入数据库（原件留 S3；库内只存 URI/快照）。
- 不把浏览器比对引擎整包搬到 Python。
- 不要求手工上传也必须经 S3。
- 不做复杂的分布式队列（Celery/Kafka）；进程内调度 + DB 任务表即可。
- 一期不对「只到一侧 PDF」做无限等待窗口；未齐套的文件继续留在 `inbound/`。

## 2. 架构总览

```text
[手工] 浏览器 ──上传──► 现有前端比对/AI ──保存──► verification_records (MySQL)

[批量] S3 inbound/{xml|old-pdf|new-pdf}/…（多上游分投）
         │
         ▼
   Batch Scheduler (08:00 / 手动)
         │  按 policyNo + 日期拼齐
         ▼
   Batch Worker (FastAPI 进程内)
         │  组装到 work/{jobId}/{policyNo}/
         │  下载；可选解析 XML；解析 PDF 页
         │  调 AI 基座或最小闭环核对
         │  生成 checks 快照 + verdict + result.json
         ▼
   verification_records + batch_jobs / batch_job_items (MySQL)
         │
         ▼
   S3 归档 → done/ 或 failed/
```

原则：

- **入口双轨，台账归一**：手工与批量最终都进 `verification_records`。
- **入库分目录、归档按合同合并**：适配多上游分别写入。
- **批量闭环在服务端**：避免浏览器无法扛批量 PDF。
- **视觉密钥与对象存储密钥只在 API 进程环境变量**。

## 3. S3 目录约定

Bucket 前缀可配置，默认逻辑前缀 `print-verify/`。

上游（情况 A：XML / 旧 PDF / 新 PDF 可能由不同系统分别写入）投递到 **分通道 inbound**：

```text
s3://{bucket}/print-verify/
  inbound/
    xml/{yyyy}/{mm}/{dd}/{policyNo}.xml          # 可选
    old-pdf/{yyyy}/{mm}/{dd}/{policyNo}.pdf      # 必填（齐套）
    new-pdf/{yyyy}/{mm}/{dd}/{policyNo}.pdf      # 必填（齐套）
  work/{jobId}/{policyNo}/                       # 跑批临时工作包
    underwriting.xml                             # 有则放入
    old-platform.pdf
    new-platform.pdf
  done/{yyyy}/{mm}/{dd}/{policyNo}/
    underwriting.xml                             # 有则保留
    old-platform.pdf
    new-platform.pdf
    result.json                                  # 对比结果快照
  failed/{yyyy}/{mm}/{dd}/{policyNo}/
    error.json
    …（已领取到的文件副本，便于排查）
```

### 规则

| 规则 | 说明 |
|---|---|
| 配对键 | 同日 `{yyyy}/{mm}/{dd}` + `{policyNo}`（文件名不含扩展名） |
| 齐套条件 | **旧 PDF + 新 PDF 都必须存在**才进入本批；缺任一侧 → 不领取，留在 `inbound` |
| XML 可选 | 无 XML 仍可跑（双侧 PDF）；有 XML 则校验 `ContNo` 与 `policyNo` 一致（规范化后） |
| 合同号不一致 | 有 XML 且 ContNo ≠ policyNo → 该项 `FAILED` |
| 固定命名 | inbound 文件名为 `{policyNo}.xml` / `{policyNo}.pdf`；归档目录内用 `underwriting.xml` / `old-platform.pdf` / `new-platform.pdf` |
| 防重复 | 领取时将齐套对象移入 `work/{jobId}/{policyNo}/`；完成后 → `done`/`failed` |
| 日期分区 | 路径中的 `{yyyy}/{mm}/{dd}`；扫描默认「当天」，手动 `prefix` 可指定日期 |
| 一期等待 | 不做跨日等待窗口；未齐套对象继续留在 inbound，待对侧到达后再跑 |

## 4. 数据模型（MySQL）

### 4.1 现有表

保留 `verification_records`，字段语义不变。增加：

- `source`：`MANUAL` | `BATCH_S3`
- `batch_item_id`：可空，关联批量明细

（若迁移成本高，一期可用 `notes`/`mode` 旁路标记；**推荐正式加列**。）

### 4.2 新表 `batch_jobs`

| 列 | 类型 | 说明 |
|---|---|---|
| id | varchar(32) PK | 任务 ID |
| created_at / updated_at / started_at / finished_at | datetime | |
| trigger | varchar(32) | `SCHEDULE` / `MANUAL` |
| status | varchar(32) | `PENDING` / `RUNNING` / `SUCCESS` / `PARTIAL` / `FAILED` |
| s3_prefix | varchar(512) | 扫描前缀 |
| total_items / success_items / failed_items | int | |
| error_summary | text | |

### 4.3 新表 `batch_job_items`

| 列 | 类型 | 说明 |
|---|---|---|
| id | varchar(32) PK | |
| job_id | varchar(32) FK index | |
| policy_no | varchar(200) index | |
| status | varchar(32) | `PENDING` / `RUNNING` / `SUCCESS` / `FAILED` / `SKIPPED` |
| s3_uri | varchar(1024) | 工作包或配对摘要 |
| xml_key / old_pdf_key / new_pdf_key | varchar(1024) | |
| mode | varchar(32) | 一般为 `THREE_WAY_REAL`（双侧必齐）；无 XML 时仍为双侧 PDF 模式 |
| verification_record_id | varchar(32) 可空 | |
| error_message | text | |
| created_at / updated_at / finished_at | datetime | |

### 4.4 连接

- 默认：`DATABASE_URL=mysql+pymysql://user:pass@host:3306/print_platform?charset=utf8mb4`
- 依赖：`pymysql`（或 `aiomysql` 若后续异步；一期同步 SQLAlchemy 即可）
- 测试：`sqlite+pysqlite:///:memory:` 继续可用
- 启动时 `create_all`（与现网一致）；另提供可选 SQL 迁移脚本说明

## 5. 批量处理流水线

对每个齐套的 `(date, policyNo)`：

1. **发现**：列出当日 `inbound/old-pdf` 与 `inbound/new-pdf` 的交集；XML 有则附上。
2. **领取**：将对应对象移入 `work/{jobId}/{policyNo}/`（标准化文件名）。
3. **下载**到本地临时目录。
4. **可选解析** XML → `ContNo`；有则校验与 `policyNo` 一致。
5. **解析** PDF（渲页 / 抽字；一期最小闭环 + 可接 vision）。
6. **核对**：产出 `checks_snapshot`、`verdict`、`stats`；写 `result.json`。
7. **写库**：`verification_records`（`source=BATCH_S3`）+ 更新 `batch_job_items`。
8. **归档**：成功 → `done/.../{policyNo}/`（含 `result.json`）；失败 → `failed/` + `error.json`。
9. **清临时文件**。

并发：进程内 worker 池，默认并发 **2**（可配置 `BATCH_CONCURRENCY`）。

## 6. API

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/api/v1/batch/run` | 手动触发一批；body 可选 `{ "prefix": "inbound/2026/11/17/" }` |
| GET | `/api/v1/batch/jobs` | 任务列表 |
| GET | `/api/v1/batch/jobs/{id}` | 任务详情含 items |
| GET | `/api/v1/batch/health` | S3 配置是否齐全、最近一次调度时间 |

鉴权：与现网验证记录一致（一期无需登录）；密钥仅环境变量。

## 7. 调度

- 使用 **APScheduler**（或等价）挂在 FastAPI lifespan。
- 环境变量：`BATCH_CRON=0 8 * * *`（默认每天 08:00，时区 `Asia/Shanghai`）。
- `BATCH_SCHEDULE_ENABLED=true/false` 便于本地关掉。
- 调度触发与手动触发共用同一 `run_batch()` 入口。

## 8. 配置（环境变量）

```text
# MySQL
DATABASE_URL=mysql+pymysql://...

# S3（兼容 AWS / MinIO）
S3_ENDPOINT_URL=          # MinIO 等可填；AWS 可空
S3_REGION=cn-north-1
S3_ACCESS_KEY_ID=
S3_SECRET_ACCESS_KEY=
S3_BUCKET=
S3_PREFIX=print-verify/
S3_FORCE_PATH_STYLE=true  # MinIO 常用

# Batch
BATCH_SCHEDULE_ENABLED=true
BATCH_CRON=0 8 * * *
BATCH_TIMEZONE=Asia/Shanghai
BATCH_CONCURRENCY=2
BATCH_TMP_DIR=.data/batch-tmp
```

## 9. 前端（一期最小）

- 保留全部手工流程。
- 「偏差清单」展示可区分来源（徽章：`手工` / `批量对象存储`）。
- 导航「批量任务」页：列表 + 详情 + 手动跑批。

## 10. 错误处理

| 情况 | 行为 |
|---|---|
| 对象存储未配置 | `batch/health` 报未就绪；调度 no-op；手动 run 返回 503 |
| 缺旧或新 PDF | **不入本批**（留 inbound）；不算 item FAILED |
| 有 XML 但 ContNo 不一致 | item FAILED；写 `error.json`；已领文件进 failed |
| AI 基座失败 | 该项 FAILED；不阻断同批其他项 |
| 进程崩溃 | `work/` 残留；下次可对超时 RUNNING 项回收（`BATCH_ITEM_STALE_MINUTES=120`） |

## 11. 测试

- 单元：inbound 路径解析、齐套拼装、policyNo 校验、done/failed 归档（模拟对象存储）。
- API：触发 run（假 S3）、jobs 列表、MySQL 与 SQLite 双测（CI 默认 SQLite）。
- 手工路径：现有 records / vision 测试不回退。

## 12. 文档与交付物

- 更新 `PRODUCT.md`、`docs/architecture.md`、`docs/batch-s3-layout.md`、`deploy/env.example`。
- 保留 `docs/ai-base-scene-prompts.md`；批量复用三场景。
- 实施计划：`docs/superpowers/plans/2026-11-17-s3-batch-mysql.md`。

## 13. 实施分期建议

| 阶段 | 内容 |
|---|---|
| P0 | MySQL 连接 + 批量表 + S3 约定解析/假客户端测试 |
| P1 | `batch/run` 端到端（发现齐套→核对→写台账→归档） |
| P2 | 08:00 调度 + health |
| P3 | 前端来源徽章 + 批量任务页 |

---

## 自检记录

- 无 TBD/TODO 占位。
- 多上游分目录入库；归档按合同号合并。
- **新旧 PDF 必齐；XML 可选。**
- 手工与批量台账结构兼容。
