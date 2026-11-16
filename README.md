# 保险电子保单比对与排障工作台

单机质检工作台：比对承保 XML、旧打印平台 PDF 和新打印平台 PDF，定位模板缺陷并归档验证记录。

默认**不需要 Docker，也不需要独立数据库**。数据落在本地 SQLite 文件 `.data/print_platform.db`；API 与前端可由同一个进程托管。

## 任意电脑立即运行

需要：

- Python 3.11 或更高
- Node.js 22.18 或更高

在仓库根目录执行：

**Windows**

```bat
start.bat
```

**macOS / Linux**

```bash
chmod +x start.sh
./start.sh
```

浏览器打开 `http://127.0.0.1:8001`。无需登录，可直接上传承保 XML 与新旧平台 PDF 开始比对。

脚本会自动：创建虚拟环境、安装依赖、构建前端、用 SQLite 启动 API，并托管 `dist/` 页面。

### 别的电脑启动失败时

窗口里会留下报错（不要关黑窗）。优先核对：

1. 安装 **Python 3.11+**（python.org，勾选 Add python.exe to PATH），不要只用微软商店占位 `python`
2. 安装 **Node.js 22+**
3. 若从别的电脑整包拷贝，先删掉失效的 `backend\.venv`，再重新 `start.bat`
4. 公司网拦截依赖时，配置 pip / npm 代理后重试
5. 端口被占用：`powershell -File .\start.ps1 -Port 8010`

已构建过、只想快速再起一次：

```powershell
.\start.ps1 -SkipBuild
```

```bash
SKIP_BUILD=1 ./start.sh
```

## 开发模式（热更新）

另开两个终端：

```bash
# 终端 1：API（SQLite）
cd backend
python -m venv .venv
.\.venv\Scripts\python -m pip install -e ".[dev]"   # Windows
# source .venv/bin/activate && pip install -e ".[dev]"  # macOS/Linux
set DATABASE_URL=sqlite+pysqlite:///../.data/print_platform.db
.\.venv\Scripts\uvicorn app.main:app --host 127.0.0.1 --port 8001

# 终端 2：Vite
npm ci
npm run dev
```

Vite 在 `http://127.0.0.1:3000`，并把 `/api` 转到 `8001`。

## AI 基座（可选）

视觉识别与语义对比可接私有化 AI 基座。密钥只放在 API 进程环境变量里，见 `.env.example`。

不配置时：有文字层的页直接用矢量文字；纯图片页走浏览器内 Tesseract。

## 检查

```bash
npm run check
```

后端（默认内存 SQLite，无需 Postgres）：

```bash
cd backend
.\.venv\Scripts\python -m pytest
```

## 工作台里要分清的三种状态

- **样例推演**：还没上传 PDF。差异来自内置示例，不能当作上线结论。
- **单边预核对**：只上传了一侧 PDF。可以和 XML 预核对，不能判定新旧平台一致。
- **三方比对**：XML 与两侧 PDF 都在。这时顶栏的通过 / 严禁上线才针对本次合同。

「多险种缺陷场景演练」页是预置场景，不读取当前工作台文件，也不连接打印平台。
