# 架构与运行方式

已确认的边界：

- 前端是现有 React 应用。比对、双屏和本地 OCR 留在浏览器。
- 后端是 `backend/` 里的一个 FastAPI 进程，前缀 `/api/v1`。
- 默认本地主库是嵌入式 **SQLite**（`.data/print_platform.db`）。生产推荐 **MySQL**（`mysql+pymysql://...`）；仍可通过 `DATABASE_URL` 切到 PostgreSQL。
- 手工：服务端归档复核人确认过的快照，不在 Python 里重算差异。
- 批量：API 进程从 S3 `inbound/{xml|old-pdf|new-pdf}/` 分通道发现齐套合同（**新旧 PDF 必齐，XML 可选**），组装到 `work/`，核对后写 `verification_records`（`source=BATCH_S3`）与批量表，再归档到 `done/` 或 `failed/`（含 `result.json`）。
- 验证记录、批量 API 与视觉识别接口无需登录。`/api/v1/auth` 仍保留但前端不再使用。
- 保单原件和识别用的页面图不入库；归档记录保存文件名与字段快照。视觉缓存只在进程内存里。
- 生产/单机模式：构建前端到 `dist/` 后，由 API 进程托管静态页与接口。
- 开发模式：Vite 把 `/api` 转到 `http://127.0.0.1:8001`。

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

未配置基座时，才使用公有云视觉密钥或浏览器内 OCR；一键核对退化为「全页识别 + 全页核对」本地编排。

## 批量验证（S3）

目录约定见 `docs/batch-s3-layout.md` 与设计稿 `docs/superpowers/specs/2026-11-17-s3-batch-mysql-design.md`。

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/api/v1/batch/run` | 手动触发；body 可选 `{ "prefix": "inbound/2026/11/17/" }` |
| GET | `/api/v1/batch/jobs` | 任务列表 |
| GET | `/api/v1/batch/jobs/{id}` | 任务详情含 items |
| GET | `/api/v1/batch/health` | S3 是否配置、调度开关、最近调度时间 |

环境变量：`S3_*`、`BATCH_SCHEDULE_ENABLED`、`BATCH_CRON`（默认 `0 8 * * *`）、`BATCH_TIMEZONE=Asia/Shanghai`、`BATCH_CONCURRENCY`。本地默认关闭调度。

可选依赖：`pip install -e ".[dev,mysql,s3,batch,pdf]"`。

## 本机测试

```bash
cd backend
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev,batch]"
.venv\Scripts\python -m pytest
```

测试默认使用内存 SQLite + Fake S3，不需要启动数据库或对象存储。
