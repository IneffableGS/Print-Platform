# 架构与运行方式

已确认的边界：

- 前端是现有 React 应用。比对、双屏和本地 OCR 留在浏览器。
- 后端是 `backend/` 里的一个 FastAPI 进程，前缀 `/api/v1`。
- 默认主库是嵌入式 **SQLite**（`.data/print_platform.db`），不依赖 Docker / Postgres。仍可通过 `DATABASE_URL` 切到 PostgreSQL。
- 服务端归档复核人确认过的快照，不在 Python 里重算差异。
- 本地账号保存在 `users` 和 `sessions`。写接口和验证记录读取都要登录。默认账号 `reviewer` / `reviewer-local`。
- 保单原件和识别用的页面图不入库。视觉缓存只在进程内存里。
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

视觉识别优先走私有化 AI 模型平台：`MODEL_BASE_URL`（须以 `/api/domain/call/` 结尾）、`MODEL_TOKEN_URL`、`MODEL_DOMAIN`、`MODEL_VERSION`、`MODEL_APP_ID`、`MODEL_CLIENT_KEY`、`MODEL_CLIENT_SEC`。

- 识别：浏览器把 PDF 渲成页图后传 `pageImage`（可用 `MODEL_IMAGE_PARAM` 改名），不上传 PDF 文件。
- 对比：只传结构化文本。
- 失败直接返回错误，不回退外部大模型。

未配置基座时，才使用公有云视觉密钥或浏览器内 OCR。

## 本机测试

```bash
cd backend
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
.venv\Scripts\python -m pytest
```

测试默认使用内存 SQLite，不需要启动数据库。
