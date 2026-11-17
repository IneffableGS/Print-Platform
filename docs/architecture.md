# 架构与运行方式

已确认的边界：

- 前端是现有 React 应用。比对、双屏和本地 OCR 留在浏览器。
- 后端是 `backend/` 里的一个 FastAPI 进程，前缀 `/api/v1`。
- 默认主库是嵌入式 **SQLite**（`.data/print_platform.db`），不依赖 Docker / Postgres。仍可通过 `DATABASE_URL` 切到 PostgreSQL。
- 服务端归档复核人确认过的快照，不在 Python 里重算差异。
- 验证记录与视觉识别接口无需登录。`/api/v1/auth` 仍保留但前端不再使用。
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

## 本机测试

```bash
cd backend
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
.venv\Scripts\python -m pytest
```

测试默认使用内存 SQLite，不需要启动数据库。
