# 瑞智核芯•电子保单核验与排障工作台

单机质检工作台：比对承保 XML、打印服务商 PDF 和打印平台 PDF，定位模板缺陷并归档验证记录。

默认**不需要 Docker，也不需要独立数据库**。数据落在本地 SQLite 文件 `.data/print_platform.db`；API 与前端可由同一个进程托管。

## Linux 服务器

目标机器安装：

- Python 3.11 或更高，以及 `python3-venv`
- 构建页面时还要 Node.js 22 或更高。如果已经带了 `dist/`，可以不装 Node
- OCR（PaddlePaddle 2.6.2）要求 CPU 支持 AVX。离线部署包已自带 `libgomp.so.1`，系统缺失时自动使用；联网源码部署若想用系统库：Debian/Ubuntu `apt install libgomp1`

拷贝源码时不要带 `backend/.venv`、`node_modules`。密钥放在仓库根目录 `.env`（从 `.env.example` 复制），不要写进仓库。

```bash
chmod +x start.sh
./start.sh
```

只检测、不启动：

```bash
./start.sh --check
```

浏览器打开 `http://127.0.0.1:8001`。未设置 `DATABASE_URL` 时使用 `.data/print_platform.db`。生产库用 MySQL 时，先执行 `docs/mysql-schema.sql`，再把 `DATABASE_URL` 设为 `mysql+pymysql://...`。青云对象存储或 AI 基座没配时，手工比对仍可启动，批量扫描和 AI 终验会降级。

批量只认两侧合同，不读 XML：新合同仍在青云 `ppf/new/年/月/日/时/`，旧合同放到仓库里的 `old-contracts/`（或 `OLD_CONTRACT_DIR`）。文件名要带合同号。配对成功后旧合同会从该目录移走。

用 systemd 常驻时，单元文件见 `deploy/print-platform.service`。把 `WorkingDirectory` 改成实际目录后：

```bash
sudo cp deploy/print-platform.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now print-platform
```

也可以用 Docker。镜像会安装批量依赖；OCR 扩展装不上时镜像仍然能构建，扫描页识别不可用：

```bash
docker compose -f deploy/docker-compose.yml up --build
```

API 在 `http://127.0.0.1:8001`，页面在 `http://127.0.0.1:8080`。

### 启动失败时

不要只截黑窗口。把下面这个文件带回来：

`.data/diagnostics/latest.txt`

同目录还有带时间的副本，以及进程输出 `server.log`。报告里只有「已填写 / 未填写」，没有密钥内容。

离线安装包在 `backend/vendor/wheels`，PaddleOCR 中文模型在 `backend/vendor/paddleocr`。虚拟环境里还没有这些包时，启动会优先用这两处本地文件安装，不再访问 PyPI。拷到不联网的机器时，请把 `backend/vendor` 一起带走。

已构建过、跳过前端构建：

```bash
SKIP_BUILD=1 ./start.sh
```

端口被占用：

```bash
PORT=8010 ./start.sh
```

## Windows 开发机

```bat
start.bat
```

或只检测：

```powershell
powershell -File .\start.ps1 -CheckOnly
```

## 开发模式（热更新）

另开两个终端：

```bash
# 终端 1：API（SQLite）
cd backend
python -m venv .venv
.\.venv\Scripts\python -m pip install -e ".[dev,s3,batch,pdf,ocr]"   # Windows
# python -m pip install -e ".[dev,s3,batch,pdf,ocr]"  # Linux
set DATABASE_URL=sqlite+pysqlite:///../.data/print_platform.db
.\.venv\Scripts\uvicorn app.main:app --host 127.0.0.1 --port 8001

# 终端 2：Vite
npm ci
npm run dev
```

Vite 在 `http://127.0.0.1:3000`，并把 `/api` 转到 `8001`。

## AI 基座（可选）

视觉识别与语义对比可接私有化 AI 基座。密钥只放在 API 进程环境变量里，见 `.env.example`。

不配置时：有文字层的页直接用矢量文字；纯图片页走浏览器内 Tesseract。AI 基座不参与新旧 PDF 的文本差异判定。

## 打印服务商与打印平台 PDF 差异

两侧 PDF 都上传后，页面会把原件提交到 `POST /api/v1/pdf-compare/tasks`。后端比较原生文字、表格、矢量/图片、页面视觉（含配准前后热力图），并在无原生文字的页上补充 OCR；二维码用 zxing 解码后比较。浏览器负责预览、同步缩放、同步滚动、坐标高亮和热力图切换。

结论分四档：一致、存在异常、需复核、无法判定。解析失败或覆盖不足时不会显示为一致。点击差异会跳到对应页。结构化报告从「导出结构化报告」下载 JSON。第五阶段标注样本的 Precision/Recall 见后端 `tests/test_pdf_compare_metrics.py`。

原件保存在 `.data/pdf-compare/{任务号}/`，任务和差异保存在 SQLite。复核标记不会改写机器结论。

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
- **单边预核对**：只上传了一侧 PDF。可以和 XML 预核对，不能判定打印服务商与打印平台一致。
- **三方比对**：XML 与两侧 PDF 都在。这时顶栏的通过 / 严禁上线才针对本次合同。

「多险种缺陷场景演练」页是预置场景，不读取当前工作台文件，也不连接打印平台。
