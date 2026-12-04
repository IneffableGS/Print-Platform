# Print-Platform 无网络 Linux 服务器离线部署说明

本文档面向**完全不联网**的 Linux x86_64 生产或测试服务器，说明如何通过离线部署包完成环境安装、数据库增量升级、服务启动、Nginx 反向代理与离线自检。

---

## 一、离线部署包结构说明

解压 `print-platform-linux-x86_64-offline.tar.gz` 后，目录结构如下：

```text
print-platform-offline/
├── dist/                          # 前端构建产物（含全量自托管字体、PDF.js、Tesseract OCR 离线资源）
│   ├── fonts/                     # 汇文明朝体、源云明体、EB Garamond、Inter、Geist Mono、Noto Sans/Serif SC
│   ├── pdfjs/                     # pdf.worker.min.mjs、cmaps、standard_fonts
│   ├── tesseract/                 # worker.min.js、SIMD/LSTM WASM 核心、chi_sim/eng 语言包
│   └── index.html                 # 零外网 CDN 引用
├── backend/
│   ├── app/                       # FastAPI 后端源码及内置提示词模板
│   ├── alembic/ & alembic.ini     # Alembic 配置
│   ├── pyproject.toml             # 依赖清单
│   └── vendor/
│       ├── wheels/                # Linux x86_64 (cp311) 全量 Python 离线 wheel 包（含 paddlepaddle / paddleocr 及依赖）
│       ├── paddleocr/             # PP-OCRv4 det / rec / cls 离线模型 + ppocr_keys_v1.txt（运行时不联网下载）
│       └── syslibs/x86_64/        # 自带 libgomp.so.1（最小化服务器常缺；缺失时后端自动预加载，无需 root）
├── vendor/
│   └── python-3.11.18-linux-x86_64.tar.gz  # 内置独立 Python 3.11.18 运行时（无需联网装 Python）
├── docs/
│   ├── mysql-schema.sql           # 全新部署用的完整 MySQL 8.0+ 建表脚本
│   ├── mysql-migration-v2.sql     # 现有数据库幂等增量升级脚本
│   └── mysql-migration-v2-rollback.sql  # 增量回滚脚本
├── scripts/
│   ├── doctor.py                  # 启动前/后离线环境诊断脚本
│   ├── ocr_smoke_test.py          # OCR 冒烟：屏蔽用户缓存与网络，验证 PaddleOCR 仅靠包内模型可用
│   └── migrate_sqlite_to_mysql.py # 历史 SQLite 数据迁入 MySQL 工具
├── deploy/
│   ├── offline-install.sh         # 一键离线安装脚本（含 OCR 栈安装与 OCR 冒烟测试）
│   ├── install-ocr-offline.sh     # PaddleOCR 离线栈安装 + 冒烟测试（--no-index --no-deps，固定版本）
│   ├── ocr-requirements-linux.txt # OCR 栈固定版本清单
│   ├── offline-verify.sh          # 一键接口与字体/离线资源自检脚本
│   ├── nginx.conf                 # Nginx 反向代理配置（含字体/WASM/mjs MIME）
│   ├── print-platform.service     # systemd 托管单元文件
│   ├── Dockerfile.backend         # 可选：离线/在线 Docker 后端镜像定义
│   ├── Dockerfile.frontend        # 可选：Docker 前端镜像定义
│   ├── docker-compose.yml         # 可选：容器编排配置
│   └── env.example                # 完整环境变量示例
├── .env.example                   # 根目录环境变量示例
├── start.sh                       # 统一启动脚本
└── DEPLOY_OFFLINE_LINUX.md        # 本文档
```

---

## 二、部署前准备

1. **上传并校验离线包**（在有传输通道的跳板机或本地拷贝后）：

```bash
sha256sum -c print-platform-linux-x86_64-offline.tar.gz.sha256
```

2. **解压至目标安装目录**（建议 `/opt/print-platform`）：

```bash
sudo mkdir -p /opt/print-platform
sudo tar -xzf print-platform-linux-x86_64-offline.tar.gz -C /opt/print-platform --strip-components=1
cd /opt/print-platform
```

---

## 三、MySQL 数据库升级或初始化

### 场景 A：已有旧版 MySQL 8.0+ 数据库（需保留现有表和数据）

1. **先做物理备份（推荐）**：

```bash
mysqldump --single-transaction --routines --triggers -h 127.0.0.1 -u root -p print_platform > backup_before_v2.sql
```

2. **执行幂等增量迁移 SQL**（可安全重复执行，不删表、不删数据）：

```bash
mysql -h 127.0.0.1 -P 3306 -u root -p print_platform < docs/mysql-migration-v2.sql
```

3. **如需回滚**（仅撤销本次新增列与索引，或直接恢复 `backup_before_v2.sql`）：

```bash
mysql -h 127.0.0.1 -P 3306 -u root -p print_platform < docs/mysql-migration-v2-rollback.sql
```

### 场景 B：全新空数据库

```bash
mysql -h 127.0.0.1 -P 3306 -u root -p < docs/mysql-schema.sql
```

> 备注：系统在无法连接 MySQL 的纯单机验证模式下，也可通过 `DATABASE_URL="sqlite+pysqlite:////opt/print-platform/.data/print_platform.db"` 启动。

---

## 四、无网一键安装与配置

1. **执行离线安装脚本**（全程 `--no-index --no-build-isolation`，不访问外网）：

```bash
cd /opt/print-platform
chmod +x start.sh deploy/*.sh
./deploy/offline-install.sh
```

脚本将自动完成：
- 校验 `dist/` 字体、`pdfjs`、`tesseract` 离线资源完整性；
- 自动解压内置 `Python 3.11.18` 至 `vendor/python/`（目标机无需预装 Python 3.11 或 `python3-venv`）；
- 创建 `backend/.venv` 并离线安装全部运行依赖（含 `pymysql`、`boto3`、`oracledb`、`pymupdf`、`opencv-python-headless`、`httpx`、`apscheduler`、`pypdfium2`、`zxing-cpp` 等）；
- 若不存在 `.env`，从 `.env.example` 生成默认 `.env`。

2. **修改 `/opt/print-platform/.env`**：

至少核对以下配置：
- `DATABASE_URL`：`mysql+pymysql://用户:密码@主机:3306/print_platform?charset=utf8mb4`
- `BOOTSTRAP_ADMIN_USERNAME` / `BOOTSTRAP_ADMIN_PASSWORD`：管理员账号
- `S3_*` / `ORACLE_*` / `DOWNLOADED_NEW_PDF_DIR`：青云对象存储与 Oracle 新平台 PDF 下载配置（内网地址）
- `MODEL_*`：私有化 AI 基座内网地址与密钥（如不启用 AI，可留空，不影响本地引擎与离线 OCR 运行）

---

## 五、启动与验收

### 1. 前台启动（推荐先跑一次验证）

```bash
cd /opt/print-platform
OFFLINE_MODE=1 SKIP_BUILD=1 HOST_ADDRESS=0.0.0.0 PORT=8001 ./start.sh
```

### 2. 离线健康与字体/静态资源自检

另开一个终端执行：

```bash
cd /opt/print-platform
./deploy/offline-verify.sh http://127.0.0.1:8001
```

通过标准：输出 `OFFLINE_VERIFY_ALL_PASSED`，包含：
- `/api/v1/health` 返回 200；
- 首页 `/` 返回 200 且不包含任何 `http://` / `https://` 外链；
- `/fonts/fonts.css` 及全部 7 套字体子表（含 `huiwen-mincho` 汇文明朝体、`genwanmin2` 源云明体）与样本 `.woff2` 均返回 200；
- `/pdfjs/pdf.worker.min.mjs`、`/tesseract/worker.min.js`、`/tesseract/lang-data/chi_sim.traineddata.gz` 均返回 200。

### 3. 注册为 systemd 后台服务（生产推荐）

```bash
sudo cp /opt/print-platform/deploy/print-platform.service /etc/systemd/system/print-platform.service
# 如需确保服务启动不尝试前端构建，可在 /opt/print-platform/.env 中加入：
# OFFLINE_MODE=1
# SKIP_BUILD=1
# HOST_ADDRESS=0.0.0.0
# PORT=8001
sudo systemctl daemon-reload
sudo systemctl enable --now print-platform
sudo systemctl status print-platform
```

### 4. Nginx 反向代理（可选）

若前置 Nginx，直接参考 `deploy/nginx.conf`，确保：
- `/api/` 转发到 `http://127.0.0.1:8001`；
- `/fonts/`、`\.mjs$`、`/tesseract/` 正确配置 MIME 类型（`font/woff2`、`application/javascript`、`application/wasm`）。

---

## 六、常见离线排障

1. **汇文明朝体或其他字体未生效**
   - 检查浏览器 Network 面板 `/fonts/fonts.css` 与 `/fonts/huiwen-mincho/result.css` 是否 200；
   - 若经前置 Nginx 代理，确认 Nginx 对 `.woff2` 返回 `font/woff2` 且未拦截 `/fonts/` 路径。
2. **报错 `libGL.so.1` 或 `libgomp.so.1` 缺失**
   - 本离线包使用 `opencv-python-headless`，一般不依赖 X11/OpenGL。
   - `libgomp.so.1`：包内已自带（`backend/vendor/syslibs/x86_64/`），系统缺失时后端加载 PaddleOCR 前会自动预加载，通常无需处理；`doctor.py` 会提示当前走的是系统库还是自带库。
   - 若仍提示缺 `glib2` 等其他系统库，再通过内网 yum/apt 源安装。
3. **OCR 冒烟测试失败 / PaddleOCR 无法导入（`Your machine doesn't support AVX`）**
   - PaddlePaddle 2.6.2 要求 CPU 支持 AVX（物理 x86_64 服务器基本都满足）。虚拟机请在宿主机开启 AVX 直通（`grep -c avx /proc/cpuinfo` 应大于 0）。
   - 不满足时 `offline-install.sh` 会在 OCR 步骤中止；此时系统只能降级到 RapidOCR 或无 OCR，扫描件/混合页比对不会得到 `verified` 结论。
   - 单独重跑：`backend/.venv/bin/python scripts/ocr_smoke_test.py --root .`
4. **启动诊断日志**
   - 查看 `/opt/print-platform/.data/diagnostics/latest.txt` 与 `/opt/print-platform/.data/diagnostics/server.log`（系统已自动脱敏密钥）。
