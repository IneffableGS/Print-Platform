# Print-Platform (CIVS) 无网络 Linux 服务器离线部署手册

本文档面向**完全不联网（无外网访问）**的 Linux x86_64 生产或测试服务器，覆盖从**准备机离线打包**到**目标服务器安装、数据库初始化/升级、服务启动（systemd 服务名：`civs`）、Nginx 反向代理、健康检查、运维启停及故障排查**的完整操作流程。

> **网络边界总览**
>
> | 阶段 | 执行位置 | 网络要求 | 说明 |
> |---|---|---|---|
> | 阶段 A：准备与构建 | 开发机 / 联网打包机 | **【需联网准备】**（若离线依赖已就绪则可离线构建） | 构建前端 `dist/`、校验 92 个 Linux wheel / Python 3.11.18 运行时 / PaddleOCR 模型 / `libgomp.so.1`（或执行 `build_offline_bundle.py`） |
> | 阶段 B：项目 tar 打包、FileZilla 上传与解压 | 开发机 → 目标 Linux 服务器 | **【仅内网/离线介质传输】** | 将整个项目 `ContractIntelligenceVerificationSystem` 压缩为 `ContractIntelligenceVerificationSystem.tar`，通过 FileZilla（SFTP 二进制模式）上传至 `/home/ruiapp/`，并直接解压至根目录 `/civs`（无额外嵌套目录） |
> | 阶段 C：安装、配置、建库、启动、验收、运维 | 目标 Linux 服务器 | **【完全离线】** | 全程不访问 PyPI、npm、GitHub、CDN 或任何外网地址 |

---

## 一、目标服务器前置条件与权限要求

### 1. 硬件与操作系统要求（目标离线服务器）

| 检查项 | 要求 | 说明 / 检查命令 |
|---|---|---|
| CPU 架构 | **x86_64 (`amd64`)** | `uname -m` 应输出 `x86_64`（离线包内的 Python、wheel 与 `libgomp.so.1` 均为 x86_64） |
| CPU 指令集 | **支持 AVX**（PaddleOCR 强要求） | `grep -c -w avx /proc/cpuinfo` 应大于 `0`；物理机基本均满足，虚拟机需宿主机开启 AVX 直通 |
| 系统 glibc | **`glibc >= 2.27`** | `ldd --version \| head -n 1`；推荐 Rocky/RHEL/Alma 8+、麒麟 Kylin V10 SP2/SP3（2.28）、openEuler 20.03+、Ubuntu 18.04+、Debian 10+。**不支持 CentOS 7（glibc 2.17）**，因 `scipy-1.17.1` 为 `manylinux_2_27` |
| 磁盘空间 | 建议可用 **≥ 5 GB** | 解压后约 1.2 GB（含虚拟环境），另预留 `.data/` 比对缓存、证据截图与日志空间（`doctor.py` 硬阈值 200 MiB，低于 1 GiB 告警） |
| 内存 | 建议 **≥ 4 GB**（启用批量并发建议 ≥ 8 GB） | 单文档比对与批量任务均采用 `spawn` 子进程隔离 |
| 基础系统工具 | `bash`、`tar`、`gzip`、`sha256sum`、`systemd`（可选）、`mysql` 客户端（如用 MySQL） | 常规 Linux 最小化安装均自带 |
| 网络端口 | 默认后端监听 `8001`（可通过 `PORT` 调整），如前置 Nginx 则需 `80`/`443` | `ss -ltnp \| grep 8001` 检查端口占用 |

### 2. 目标服务器**无需**预装的组件

- **无需**系统预装 Python 3.11 或 `python3-venv`（离线包已自带独立 `Python 3.11.18` 运行时）。
- **无需**安装 Node.js / npm（离线包已含构建完成的 `dist/` 静态产物，由 FastAPI 进程或 Nginx 直接托管）。
- **无需**在服务器上安装 Chrome/Chromium/Playwright（前端在用户端浏览器运行；服务端 PDF 渲染基于 `pymupdf` / `pypdfium2` + `opencv-python-headless`，无 X11/OpenGL 依赖）。
- **无需**安装 Oracle Instant Client（`oracledb` 以纯 Python Thin 模式运行）。
- **无需**通过 `yum`/`apt` 安装 `libgomp1`（离线包已在 `backend/vendor/syslibs/x86_64/libgomp.so.1` 自带并在加载 PaddleOCR 前自动预加载，非 root 用户也可生效）。

### 3. 执行用户与权限约定

- 本手册全程使用 **`root`** 用户执行安装、解压、环境配置、服务启停及 `systemd` / Nginx 配置（无需额外创建运维账号）。

---

## 二、离线部署包结构说明

解压 `print-platform-linux-x86_64-offline.tar.gz` 后，目录结构如下：

```text
print-platform-offline/
├── dist/                          # 前端预构建产物（零外网 CDN 引用）
│   ├── assets/                    # 打包后的 JS/CSS 与本地图片资源
│   ├── fonts/                     # 7 套全量自托管字体（汇文明朝体、源云明体、EB Garamond、Inter、Geist Mono、Noto Sans/Serif SC）
│   ├── pdfjs/                     # pdf.worker.min.mjs、169 个 cmaps、16 个 standard_fonts
│   ├── tesseract/                 # 浏览器端纯图兜底 OCR（worker.min.js、3 套 WASM 核心、chi_sim/eng 语言包）
│   └── index.html                 # 仅引用站内相对路径，零外链
├── backend/
│   ├── app/                       # FastAPI 后端源码及内置提示词模板（prompts/）
│   ├── alembic/ & alembic.ini     # Alembic 迁移脚本
│   ├── pyproject.toml             # 依赖清单（含 scipy、pymupdf、opencv-python-headless 等）
│   └── vendor/
│       ├── wheels/                # 92 个 Linux x86_64 (cp311) 全量离线 wheel（含核心/批量/Oracle/S3/PaddleOCR 全栈）
│       ├── paddleocr/             # PP-OCRv4 det / rec / cls 离线模型 + ppocr_keys_v1.txt（运行时不联网下载）
│       └── syslibs/x86_64/        # 自带 libgomp.so.1（最小化服务器缺失时后端自动预加载，无需 root）
├── vendor/
│   └── python-3.11.18-linux-x86_64.tar.gz  # 内置独立 Python 3.11.18 运行时（含 pip/setuptools）
├── docs/
│   ├── mysql-schema.sql           # 全新部署完整 MySQL 8.0+ 建表脚本
│   ├── mysql-migration-v2.sql     # 存量库幂等增量升级脚本
│   ├── mysql-migration-v2-rollback.sql  # 增量回滚脚本
│   └── DEPLOY_OFFLINE_LINUX.md    # 本部署手册
├── scripts/
│   ├── doctor.py                  # 启动前/后离线环境诊断脚本（输出脱敏报告）
│   ├── ocr_smoke_test.py          # OCR 冒烟测试（屏蔽用户缓存与网络，验证仅靠包内模型识别）
│   └── migrate_sqlite_to_mysql.py # 历史 SQLite 数据幂等迁入 MySQL 工具
├── deploy/
│   ├── offline-install.sh         # 一键离线安装脚本（含 glibc 检查、venv、依赖、OCR 栈安装与冒烟测试）
│   ├── install-ocr-offline.sh     # PaddleOCR 离线栈安装 + 冒烟测试（--no-index --no-deps，固定版本）
│   ├── ocr-requirements-linux.txt # PaddleOCR 离线栈 29 个固定版本清单
│   ├── offline-verify.sh          # 一键接口、零外链、7 套字体与离线资源自检脚本
│   ├── nginx.conf                 # Docker 用 Nginx 参考配置（宿主机部署请使用本文第七节配置）
│   ├── print-platform.service     # systemd 托管单元模板文件（部署时注册为 civs.service）
│   └── env.example                # 完整环境变量参考示例
├── .env.example                   # 根目录环境变量模板
├── start.sh                       # 统一启动脚本（自动读取 .env，优先使用内置 Python 与离线 wheel）
└── DEPLOY_OFFLINE_LINUX.md        # 根目录副本
```

---

## 三、阶段 A：部署包准备（在开发机 / 准备机执行）

> **网络标记**：
> - 若仓库中已有齐全的 `backend/vendor/wheels/`（92 个 `.whl`）、`backend/vendor/paddleocr/`、`backend/vendor/syslibs/x86_64/libgomp.so.1`、`offline_wheels/python-3.11.18-linux-x86_64.tar.gz` 与 `node_modules/`，重新构建与打包**可完全离线**完成。
> - 若在全新克隆的仓库中首次补齐 wheel / Python 归档 / npm 依赖，则该准备步骤**【需要联网】**（仅在准备机执行，绝不在离线目标服务器上执行）。

### 1. 【按需联网】确认准备机离线素材齐全

在仓库根目录确认以下目录/文件存在且完整：
- `node_modules/`（如缺失需在准备机联网执行 `npm ci`）
- `offline_wheels/python-3.11.18-linux-x86_64.tar.gz`（Linux x86_64 standalone Python 3.11.18）
- `backend/vendor/wheels/*.whl`（Linux x86_64 `cp311` 全量 92 个 wheel，覆盖核心 + `[dev,mysql,s3,oracle,batch,pdf]` + `deploy/ocr-requirements-linux.txt`）
- `backend/vendor/paddleocr/{det,rec,cls}/inference.pd{model,iparams}` 与 `ppocr_keys_v1.txt`
- `backend/vendor/syslibs/x86_64/libgomp.so.1`

### 2. 【准备机】生成最新离线部署包与校验文件

> **执行用户**：普通开发/构建用户（无需 root）；**前置条件**：准备机已安装 Python 3.11+ 和 Node.js 22+（若已提前 `npm run build` 生成最新 `dist/`，可加 `--skip-build`）。

```bash
# 在仓库根目录执行（自动执行 npm run build、零外链校验、OCR 资产完整性校验、统一 LF 换行并打包）
python3 scripts/build_offline_bundle.py
```

如已在准备机完成 `npm run build`，可跳过前端重构建直接打包：

```bash
python3 scripts/build_offline_bundle.py --skip-build
```

产物位于 `dist-offline/`：
- `dist-offline/print-platform-linux-x86_64-offline.tar.gz`
- `dist-offline/print-platform-linux-x86_64-offline.tar.gz.sha256`

> **打包说明**：脚本内置硬校验，若 `dist/` 含任何外网 CDN 链接、或缺少任一字体/PDF.js/Tesseract/OCR 模型/关键 wheel/`libgomp.so.1`，会直接报错中止，防止产出残缺离线包。同时会强制将所有 `.sh` 脚本转为 Unix LF 换行并赋予 `0755` 权限。

### 3. 【可选·仅 Docker 离线场景，需联网构建镜像】

本手册默认且**强烈推荐宿主机离线包部署**（零容器依赖、自带完整 PaddleOCR）。如业务强制使用 Docker Compose，**严禁**在无网服务器上运行 `docker compose up --build`（`Dockerfile.backend` 含 `apt-get` 且默认不装 OCR 栈，`Dockerfile.frontend` 含 `npm ci`）。必须先在联网机器构建/拉取镜像并导出，再传入离线服务器加载：

```bash
# 【联网构建机】构建并导出镜像（示例）
docker pull --platform linux/amd64 mysql:8.0
docker compose -f deploy/docker-compose.yml build
docker save -o print-platform-images.tar mysql:8.0 print-platform-api:latest print-platform-web:latest

# 【完全离线目标服务器】加载镜像
docker load -i print-platform-images.tar
```

---

## 四、阶段 B：将项目压缩为 `ContractIntelligenceVerificationSystem.tar`、FileZilla 上传并解压至 `/civs`

本阶段从**将整个项目 `ContractIntelligenceVerificationSystem` 压缩为 `ContractIntelligenceVerificationSystem.tar` 并通过 FileZilla 上传至无网 Linux 服务器 `/home/ruiapp/` 目录**开始，最终直接解压到服务器根目录 `/civs`（保证 `/civs/` 下直接是 `start.sh`、`backend/`、`dist/` 等文件，**不再多套一层目录**）。

### 1. 【开发机】将项目压缩为 `ContractIntelligenceVerificationSystem.tar`

压缩前请确认项目根目录已包含最新构建产物 `dist/` 以及离线依赖（`offline_wheels/python-3.11.18-linux-x86_64.tar.gz`、`backend/vendor/wheels/*.whl`、`backend/vendor/paddleocr/`、`backend/vendor/syslibs/x86_64/libgomp.so.1`）。

为减小传输体积并避免把 Windows 本机开发产物带入 Linux，**建议打包时排除** `node_modules`、`backend/.venv`、`.data`、`dist-offline`、`.git`、`__pycache__` 与本机 `.env`：

```powershell
# 1) 进入项目上级目录（示例项目位于 D:\ContractIntelligenceVerificationSystem，则先进入 D:\）
cd D:\

# 2) 将整个项目打包为 D:\ContractIntelligenceVerificationSystem.tar（排除 Windows 本机缓存与虚拟环境）
#    -c 创建归档，-f 指定输出文件名；此命令会在压缩包内保留一层 ContractIntelligenceVerificationSystem/ 顶层目录
tar --exclude="ContractIntelligenceVerificationSystem/node_modules" `
    --exclude="ContractIntelligenceVerificationSystem/backend/.venv" `
    --exclude="ContractIntelligenceVerificationSystem/.data" `
    --exclude="ContractIntelligenceVerificationSystem/dist-offline" `
    --exclude="ContractIntelligenceVerificationSystem/.git" `
    --exclude="ContractIntelligenceVerificationSystem/__pycache__" `
    --exclude="ContractIntelligenceVerificationSystem/.env" `
    -cf ContractIntelligenceVerificationSystem.tar ContractIntelligenceVerificationSystem

# 3) （可选）计算本地 SHA256 哈希，便于上传后在 Linux 端核对文件未损坏
Get-FileHash D:\ContractIntelligenceVerificationSystem.tar -Algorithm SHA256
```

> **提示**：如果你是在项目目录内部（`D:\ContractIntelligenceVerificationSystem\`）全选文件打包，压缩包内可能没有外层目录。下文第 3 步会先用 `tar -tf` 查看包内路径，再决定解压时是否加 `--strip-components=1`，确保无论哪种打法都不会在 `/civs` 下多出一层目录。

### 2. 【开发机】通过 FileZilla 上传至服务器 `/home/ruiapp/` 目录

1. 打开 FileZilla，新建站点或快速连接目标无网 Linux 服务器：
   - **协议**：选择 **SFTP - SSH File Transfer Protocol**（端口通常为 `22`）；
   - **登录信息**：填写内网服务器 IP、用户名与密码/密钥。
2. 在 FileZilla 菜单栏确认 **传输 → 传输类型 → 二进制（Binary）**，防止压缩包或 `.sh` 脚本因文本模式转换损坏。
3. 将本地的 `ContractIntelligenceVerificationSystem.tar` 拖拽上传至服务器 **`/home/ruiapp/`** 目录（即最终路径为 `/home/ruiapp/ContractIntelligenceVerificationSystem.tar`）。

### 3. 【完全离线·目标服务器】切换 `root`、环境预检与 tar 包结构确认

> **执行用户**：`root`

```bash
# 1) 切换到 root 用户
su - root

# 2) 检查服务器硬件与系统基线（必须为 x86_64、AVX > 0、glibc >= 2.27）
uname -m                               # 应输出 x86_64
grep -c -w avx /proc/cpuinfo || true   # 应大于 0（PaddleOCR 强依赖 AVX）
ldd --version | head -n 1              # 应 >= 2.27（CentOS 7 为 2.17，不满足）

# 3) 确认压缩包已完整上传至 /home/ruiapp/，并可与开发机 Get-FileHash 输出的 SHA256 核对
ls -lh /home/ruiapp/ContractIntelligenceVerificationSystem.tar
sha256sum /home/ruiapp/ContractIntelligenceVerificationSystem.tar

# 4) 查看压缩包前 10 条路径，判断是否多包了一层项目目录（非常关键）
tar -tf /home/ruiapp/ContractIntelligenceVerificationSystem.tar | head -n 10
```

根据第 4 步 `tar -tf` 的输出，对照下表选择下一步的解压命令：
- **情况 A（常见）**：输出路径前缀带有一层目录，例如 `ContractIntelligenceVerificationSystem/start.sh`、`ContractIntelligenceVerificationSystem/backend/...` → 解压时**必须**加 `--strip-components=1`，把外层目录剥掉，直接铺进 `/civs/`。
- **情况 B**：输出路径直接是 `start.sh`、`backend/...`（或 `./start.sh`、`./backend/...`），没有项目外层目录 → 解压时**不要**加 `--strip-components=1`，直接解压到 `/civs/` 即可。

### 4. 【完全离线·目标服务器】创建 `/civs`、解压（不嵌套）并修正脚本格式与权限

> **执行用户**：`root`

```bash
# 1) 在根目录 / 下创建目标项目目录 /civs
mkdir -p /civs

# 2) 解压到 /civs（二选一，按第 3 步 tar -tf 的判断结果执行）
#    【情况 A】包内带有一层外层目录（如 ContractIntelligenceVerificationSystem/start.sh）—— 剥掉第 1 层目录直接落入 /civs：
tar -xf /home/ruiapp/ContractIntelligenceVerificationSystem.tar -C /civs --strip-components=1
#    【情况 B】包内本身无外层目录（直接就是 start.sh / backend/）—— 请注释上面一行，改用下面这行：
# tar -xf /home/ruiapp/ContractIntelligenceVerificationSystem.tar -C /civs

# 3) 验证目录结构：确认 /civs 下直接就是核心文件，没有多嵌套一层目录
ls -la /civs/start.sh /civs/deploy/offline-install.sh /civs/dist/index.html

# 4) 清理可能从 Windows 带入的虚拟环境与本机 .env（避免干扰 Linux 离线安装）
rm -rf /civs/backend/.venv /civs/.env

# 5) 关键：Windows 打包的 .sh 脚本可能是 CRLF 换行或无执行权限，统一转为 Unix LF 并赋予执行权
sed -i 's/\r$//' /civs/start.sh /civs/deploy/*.sh
chmod +x /civs/start.sh /civs/deploy/*.sh
```

> **命令参数与输出说明**：
> - `-x` 表示解包，`-f` 指定 tar 文件路径，`-C /civs` 指定解压目标根目录为 `/civs`。
> - `--strip-components=1` 表示剥离归档路径中的第 1 层目录，从而保证不会出现 `/civs/ContractIntelligenceVerificationSystem/...` 的二次嵌套；第 3 步 `ls -la` 若能直接看到三个文件即说明平铺成功。
> - 若在 Windows 用自带 `bsdtar` 打包，Linux `GNU tar` 解压时可能打印 `tar: Ignoring unknown extended header keyword 'SCHILY.fflags'`，这是 Windows/BSD 文件标志扩展头提示，**完全无害**（可忽略，或在 Linux 端加 `--warning=no-unknown-keyword` 屏蔽，或在 Windows 打包时加 `--format=ustar`）。
> - `deploy/offline-install.sh` 会自动兼容 `/civs/offline_wheels/`（含 `python-3.11.18-linux-x86_64.tar.gz`）和 `/civs/backend/vendor/wheels/`，无需手动调整目录。
> - 解压验证无误后，如需清理安装包可按需执行 `rm -f /home/ruiapp/ContractIntelligenceVerificationSystem.tar`。

---

## 五、阶段 C：完全离线安装依赖与环境配置（目标服务器）

### 1. 【完全离线】一键安装 Python 运行时、后端依赖与 PaddleOCR 栈

> **执行用户**：`root`；**前置条件**：当前目录为 `/civs`。

```bash
cd /civs
./deploy/offline-install.sh
```

脚本全程使用 `--no-index --no-build-isolation` / `--no-index --no-deps`，**零网络请求**，依次自动完成 5 步：
1. 校验 `dist/`（前端、7 套字体、PDF.js、Tesseract）与 SQL 脚本完整性；
2. 解压内置 `Python 3.11.18` 至 `/civs/vendor/python/`，并校验 `glibc >= 2.27`；
3. 创建隔离虚拟环境 `/civs/backend/.venv`；
4. 离线安装全部核心/批量/MySQL/S3/Oracle/PDF 依赖，随后调用 `deploy/install-ocr-offline.sh` 按 `deploy/ocr-requirements-linux.txt` 安装 PaddleOCR 离线栈并执行 `scripts/ocr_smoke_test.py`（屏蔽用户缓存与网络，验证仅靠包内 `backend/vendor/paddleocr` 模型识别成功）；
5. 若尚无 `.env`，自动从 `.env.example` 生成并写入 `OFFLINE_MODE=1`、`SKIP_BUILD=1`，最后校验全部核心模块导入并运行 `scripts/doctor.py post`。

> **注意事项**：
> - 默认使用包内 `vendor/python/bin/python3`（CPython 3.11.18），与所有 `cp311` wheel 严格匹配。**不要**设置 `USE_SYSTEM_PYTHON=1`，除非确认系统自带的是 Python 3.11。
> - 如需重新创建虚拟环境（例如升级版本后清理旧包），执行：`REBUILD_VENV=1 ./deploy/offline-install.sh`。

### 2. 【完全离线】配置环境变量 `/civs/.env`

> **执行用户**：`root`；修改后建议设置 `chmod 600 /civs/.env` 保护密钥。

```bash
cd /civs
vi .env
chmod 600 .env
```

按实际场景核对并填写以下关键配置项：

```dotenv
# === 1. 离线运行与服务监听（offline-install.sh 已默认写入前两项） ===
OFFLINE_MODE=1
SKIP_BUILD=1
HOST_ADDRESS=0.0.0.0
PORT=8001

# === 2. 应用主数据库配置（二选一：决定系统把比对任务、差异记录、验收台账存在哪里） ===
# 方案 A（生产推荐）：内网 MySQL 8.0+（10.10.40.207:3306，库名 ppf，表 pub_email_send 等）
# 注意：密码中若包含 % 需 URL 编码为 %25（例如 %%% 写成 %25%25%25）
DATABASE_URL="mysql+pymysql://verify:<MYSQL_PASSWORD_URL_ENCODED>@10.10.40.207:3306/ppf?charset=utf8mb4"
# 方案 B（无 MySQL 单机验证时使用）：内置本地 SQLite（注意 Linux 绝对路径为四斜杠 sqlite+pysqlite:////...）
# DATABASE_URL="sqlite+pysqlite:////civs/.data/print_platform.db"

# === 3. 初始管理员账号（首次启动自动创建，请按需修改） ===
BOOTSTRAP_ADMIN_USERNAME="17018690"
BOOTSTRAP_ADMIN_PASSWORD="<CHANGE_ADMIN_PASSWORD>"

# === 4. 本地文件存储与性能参数（均按需自动建目录） ===
STATIC_DIR="/civs/dist"
PDF_COMPARE_DIR="/civs/.data/pdf-compare"
EVIDENCE_DIR="/civs/.data/evidence"
DOWNLOADED_QINGCLOUD_PDF_DIR="/civs/.data/qingcloud-pdfs"
DOWNLOADED_NEW_PDF_DIR="/civs/.data/new-pdfs"
OLD_CONTRACT_DIR="/tmp/pdf"
COMPARE_USE_SUBPROCESS="true"
COMPARE_TASK_TIMEOUT_SECONDS="480"
COMPARE_MAX_PAGES="300"
# 根据服务器 CPU 核数与并发度显式设置（避免被 OMP_NUM_THREADS=1 限速）
PADDLE_OCR_CPU_THREADS="4"

# === 5. 青云对象存储（S3 兼容，批量扫描基准/目标 PDF 依赖以下配置） ===
S3_ENDPOINT_URL="https://s3zjqstest.ruiinsurance.com"
S3_REGION="bjt"
S3_ACCESS_KEY_ID="<见本地 .env 或运维台账>"
S3_SECRET_ACCESS_KEY="<见本地 .env 或运维台账>"
S3_BUCKET="ppfverify"
S3_PREFIX="pdf-verify/"
S3_NEW_PDF_ROOT="pdf/"
S3_OLD_PDF_ROOT="pdf/old/"
S3_FORCE_PATH_STYLE="true"
S3_UPLOAD_RESULT_JSON="true"

# === 6. 批量任务数据源（MySQL pub_email_send 或 Oracle 10.0.15.115 PUBDATA.PUB_EMAIL_SEND） ===
# 默认 qingcloud_mysql：复用上方 DATABASE_URL（ppf.pub_email_send 表，字段 BUSINESS_NO / EDOR_URL）
BATCH_PIPELINE_MODE="qingcloud_mysql"
# 如批量任务需直接查询内网 Oracle 10.0.15.115:1521/dev4（库表 PUBDATA.PUB_EMAIL_SEND），请改为：
# BATCH_PIPELINE_MODE="qingcloud_oracle"
# ORACLE_HOST="10.0.15.115"
# ORACLE_PORT="1521"
# ORACLE_SERVICE_NAME="dev4"
# ORACLE_USER="<ORACLE_USER>"
# ORACLE_PASSWORD="<ORACLE_PASSWORD>"
# ORACLE_SCHEMA="PUBDATA"
# ORACLE_TABLE="PUB_EMAIL_SEND"
# ORACLE_POLICY_NO_COLUMN="BUSINESS_NO"
# ORACLE_EDOR_URL_COLUMN="EDOR_URL"

# === 7. 可选私有化 AI 基座（内网 GLM-5.3-Flash，留空不影响 PDF 比对与 OCR） ===
# MODEL_BASE_URL="http://10.0.131.90/api/domain/call/"
# MODEL_TOKEN_URL="http://10.0.131.90/api/getToken"
# MODEL_DOMAIN="dypthtyz161794814353626"
# MODEL_VERSION="1.0"
# MODEL_APP_ID="aikb"
# MODEL_CLIENT_KEY="<见本地 .env>"
# MODEL_CLIENT_SEC="<见本地 .env>"
```

> **说明**：`start.sh` 在脚本开头即自动加载 `.env`（且命令行显式传入的环境变量优先级更高），并会自动创建 `.data/diagnostics` 等本地目录；`PDF_COMPARE_DIR`、`EVIDENCE_DIR`、`DOWNLOADED_NEW_PDF_DIR` 均由应用在写入时自动创建。

---

## 六、阶段 D：数据库初始化或增量升级（完全离线）

> **执行用户**：具备目标 MySQL 库 DDL 权限的操作员（使用内网 `mysql` 客户端）。

### 场景 A：全新空 MySQL 8.0+ 数据库（生产首装）

```bash
cd /civs
mysql -h 127.0.0.1 -P 3306 -u root -p < docs/mysql-schema.sql
```

建议为应用创建最小权限业务账号（示例）：

```bash
mysql -h 127.0.0.1 -P 3306 -u root -p -e "
CREATE USER IF NOT EXISTS 'print_user'@'%' IDENTIFIED BY 'CHANGE_STRONG_PASSWORD';
GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, ALTER, INDEX ON print_platform.* TO 'print_user'@'%';
FLUSH PRIVILEGES;
"
```

### 场景 B：已有库 `ppf`（已跑过初始建表 SQL，保留数据增量升级）

`docs/mysql-migration-v2.sql` 面向**存量库 ppf**：不建库、不删表；缺表才建、缺列/索引才补。库名校验失败会 `SIGNAL` 中止。

1. **先做逻辑备份（强烈推荐）**：

```bash
mysqldump --single-transaction --routines --triggers -h 127.0.0.1 -P 3306 -u root -p ppf > /civs/backup_before_v2_$(date +%Y%m%d_%H%M%S).sql
```

2. **执行幂等增量迁移 SQL**（可安全重复执行，不删表、不删数据）：

```bash
cd /civs
mysql -h 127.0.0.1 -P 3306 -u root -p ppf < docs/mysql-migration-v2.sql
```

3. **升级后启动应用**，让 `ensure_schema()` 完成 round 链纠错并写入 `pp_schema_meta.schema_release`。

4. **如需回滚**：仅支持用升级前 `mysqldump` 全量恢复。`docs/mysql-migration-v2-rollback.sql` **故意不执行 DROP COLUMN**；执行该文件只会输出备份恢复指引。
### 场景 C：无 MySQL 的纯离线单机验证（SQLite）

无需手工建库。在 `.env` 中配置：

```dotenv
DATABASE_URL="sqlite+pysqlite:////civs/.data/print_platform.db"
```

应用启动时 `ensure_schema()` 会自动建表并开启 WAL 模式。后续若切换回 MySQL，可用自带工具幂等迁移历史数据：

```bash
cd /civs
backend/.venv/bin/python scripts/migrate_sqlite_to_mysql.py \
  --sqlite .data/print_platform.db \
  --mysql "mysql+pymysql://print_user:CHANGE_STRONG_PASSWORD@127.0.0.1:3306/print_platform?charset=utf8mb4"
```

---

## 七、阶段 E：服务启动与 Nginx 反向代理（完全离线）

### 1. 启动前只检不启（推荐）

> **执行用户**：`root`

```bash
cd /civs
./start.sh --check
```

确认输出 `诊断结论：可启动` 且 `检测完成，未启动服务。`。

### 2. 前台试启动验证

```bash
cd /civs
./start.sh
```

若 `.env` 未设置监听地址/端口，也可通过命令行临时覆盖：

```bash
OFFLINE_MODE=1 SKIP_BUILD=1 HOST_ADDRESS=0.0.0.0 PORT=8001 ./start.sh
```

看到 `Uvicorn running on http://0.0.0.0:8001` 后，新开终端完成第八节健康检查，确认无误后 `Ctrl+C` 停止前台进程，再切换为 `systemd` 托管。

> **重要提示**：直接运行 `./start.sh` 属于**前台启动**，附属于当前 SSH 终端会话。一旦关闭 SSH 窗口，前台进程会被系统自动终止。生产环境务必按下方第 3 步切换为 `systemd` 后台常驻服务 `civs`。

### 3. 注册为 systemd 后台常驻服务 `civs`（生产推荐）

> **执行用户**：`root` 或 `sudo` 用户

**步骤 1：停止可能残留的前台进程**（避免占用 `8001` 端口导致后台服务启动失败）

```bash
pkill -f "uvicorn app.main:app" || true
# 验证 8001 端口已释放（无输出即表示已释放）
ss -ltnp | grep 8001
```

**步骤 2：复制并注册为 `civs.service`**

```bash
sudo cp /civs/deploy/print-platform.service /etc/systemd/system/civs.service
```

> **注意**：仅执行 `cp` 命令只是将配置文件复制到了系统目录，**不会**自动加载配置或启动后台服务，必须继续完成后续的核对与 `systemctl` 启动步骤。

**步骤 3：核对 `/etc/systemd/system/civs.service` 配置**

编辑 `/etc/systemd/system/civs.service`，确认 `[Service]` 段中的 `User`、`Group`、`WorkingDirectory`、`EnvironmentFile` 与 `ExecStart` 均指向 `root` 与 `/civs`：

```ini
[Unit]
Description=CIVS (Print Platform)
After=network.target

[Service]
Type=simple
User=root
Group=root
WorkingDirectory=/civs
EnvironmentFile=-/civs/.env
ExecStart=/civs/start.sh
Restart=on-failure
RestartSec=5

[Install]
WantedBy=multi-user.target
```

**步骤 4：重载 systemd 配置、设置开机自启并立即启动 `civs` 服务**

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now civs
sudo systemctl status civs --no-pager
```

*验证标准*：`systemctl status civs` 输出中显示 **`active (running)`**，即表示 `civs` 服务已成功在后台常驻运行，此时关闭 SSH 窗口或断开连接，服务均不会中断。

### 4. 前置 Nginx 反向代理（可选，宿主机配置）

> **注意**：`deploy/nginx.conf` 中的 `http://api:8000` 与 `/usr/share/nginx/html` 为 Docker Compose 内部路径。宿主机部署若使用本机 Nginx，请按以下配置写入 `/etc/nginx/conf.d/print-platform.conf`（`client_max_body_size 100m` 与 `540s` 超时已与后端 `COMPARE_TASK_TIMEOUT_SECONDS=480` 及 `PDF_DOWNLOAD_MAX_SIZE_MB=100` 对齐）：

```nginx
server {
  listen 80;
  server_name _;
  client_max_body_size 100m;

  location /api/ {
    proxy_pass http://127.0.0.1:8001;
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_connect_timeout 30s;
    proxy_send_timeout 540s;
    proxy_read_timeout 540s;
  }

  # 自托管 7 套 WebFont（woff2）与 CSS
  location /fonts/ {
    root /civs/dist;
    types {
      text/css css;
      font/woff2 woff2;
      font/woff woff;
      font/ttf ttf;
      font/otf otf;
    }
    add_header Cache-Control "public, max-age=31536000, immutable";
  }

  # 离线 Tesseract OCR worker / wasm.js / gzip 语言包
  location /tesseract/ {
    root /civs/dist;
    types {
      application/javascript js mjs;
      application/wasm wasm;
      application/gzip gz;
    }
    add_header Cache-Control "public, max-age=86400";
  }

  # pdf.js ES module worker（必须返回 application/javascript）
  location ~* \.mjs$ {
    root /civs/dist;
    types {
      application/javascript mjs;
    }
    add_header Cache-Control "no-cache";
  }

  location / {
    root /civs/dist;
    try_files $uri $uri/ /index.html;
  }
}
```

校验并重载 Nginx（`root` / `sudo`）：

```bash
sudo nginx -t && sudo systemctl reload nginx
```

> **提示**：如不使用 Nginx，FastAPI 进程本身已在 `http://<服务器IP>:8001` 直接托管全部前端、字体、PDF.js、Tesseract 与 `/api/v1/*` 接口，且已在 `app/main.py` 内置 `.mjs`/`.wasm`/`.woff2` MIME 注册。

---

## 八、阶段 F：健康检查与上线验收（完全离线）

> **执行用户**：应用运行账号或 `root`

### 1. 一键离线接口、零外链与静态资源自检

```bash
cd /civs
./deploy/offline-verify.sh http://127.0.0.1:8001
# 若经前置 Nginx 访问，同时再测一次 Nginx 入口：
# ./deploy/offline-verify.sh http://127.0.0.1:80
```

验收通过标准：末尾输出 `OFFLINE_VERIFY_ALL_PASSED`，确认：
- `/api/v1/health` 返回 `200`（数据库连接正常）；
- 首页 `/` 返回 `200` 且零 `http://` / `https://` 外网引用；
- `/fonts/fonts.css`、全部 7 套字体子表及样本 `.woff2` 返回 `200`；
- `/pdfjs/pdf.worker.min.mjs`、`/tesseract/worker.min.js`、`/tesseract/core/tesseract-core-simd-lstm.wasm.js`、`chi_sim`/`eng` 语言包均返回 `200`。

### 2. API 健康状态与 OCR 冒烟复核

```bash
# 1) 查看数据库与服务健康详情
curl -fsS http://127.0.0.1:8001/api/v1/health; echo

# 2) 查看批量通道配置健康状态（需登录或按需查看）
curl -fsS http://127.0.0.1:8001/api/v1/batch/health; echo

# 3) 独立复验 PaddleOCR 离线推理（屏蔽 HOME/网络；关闭会 SIGILL 的 IR 融合）
cd /civs
FLAGS_use_mkldnn=0 FLAGS_enable_mkldnn=0 FLAGS_enable_ir_optim=0 PADDLE_OCR_DISABLE_MKLDNN=1 \
  backend/.venv/bin/python scripts/ocr_smoke_test.py --root /civs
```

### 3. 浏览器端抽检（内网终端浏览器）

1. 访问 `http://<服务器IP>:8001`（或 Nginx 入口），使用 `.env` 中的管理员账号登录；
2. 打开浏览器开发者工具 **Network** 面板刷新页面，确认无指向公网域名的请求，所有 `/fonts/*`、`/pdfjs/*`、`assets/*` 状态为 `200`；
3. 上传一对测试用旧/新保单 PDF 执行双版本比对，确认可正常完成并展示差异与页面渲染。

---

## 九、阶段 G：停止、重启、日志查看与版本升级（完全离线）

### 1. systemd 托管方式（推荐，服务名：`civs`）

> **执行用户**：`root` 或 `sudo` 用户

```bash
# 查看运行状态
sudo systemctl status civs --no-pager

# 停止服务
sudo systemctl stop civs

# 启动服务
sudo systemctl start civs

# 重启服务（修改 .env 或升级后执行）
sudo systemctl restart civs

# 实时查看 systemd 日志
sudo journalctl -u civs -f -n 100
```

### 2. 前台/手工启动方式

- 前台运行终端中按 `Ctrl+C` 停止；
- 若后台启动需查找并停止进程：

```bash
pkill -f "uvicorn app.main:app" || true
```

### 3. 应用诊断与运行日志位置

- 启动前/后脱敏诊断报告：`/civs/.data/diagnostics/latest.txt`（及同目录 `startup-YYYYMMDD-HHMMSS.txt`）
- 进程运行输出日志：`/civs/.data/diagnostics/server.log`

```bash
tail -n 100 /civs/.data/diagnostics/latest.txt
tail -f /civs/.data/diagnostics/server.log
```

### 4. 离线平滑升级与回滚

> **执行用户**：`root` / `sudo` + 应用运行账号

```bash
# 1) 停止服务并备份当前版本目录（保留 .env 与 .data）
sudo systemctl stop civs
sudo cp -a /civs /civs.bak.$(date +%Y%m%d_%H%M%S)

# 2) 若涉及数据库变更，先按第六节备份 MySQL 并执行 docs/mysql-migration-v2.sql

# 3) 覆盖解压新版 tar 包至 /civs（按需加 --strip-components=1 剥掉外层目录；若包内未带 .env/.data 则不会覆盖现有配置与数据）
tar -xf /home/ruiapp/ContractIntelligenceVerificationSystem.tar -C /civs --strip-components=1
sed -i 's/\r$//' /civs/start.sh /civs/deploy/*.sh
chmod +x /civs/start.sh /civs/deploy/*.sh

# 4) 重新执行离线安装（更新增量依赖并复验 OCR 冒烟；如大版本升级建议加 REBUILD_VENV=1）
cd /civs
./deploy/offline-install.sh

# 5) 启动并验证
sudo systemctl start civs
./deploy/offline-verify.sh http://127.0.0.1:8001
```

---

## 十、常见离线故障排查

| 现象 / 报错 | 原因 | 离线排查与处理 |
|---|---|---|
| **关闭 SSH 终端后服务自动停止**（即使已执行 `cp` 复制 `.service` 文件） | 仅复制配置文件不会让系统加载或启动后台服务；实际运行的仍是当前 SSH 终端里用 `./start.sh` 启动的前台进程，SSH 断开后前台进程会被系统终止 | 按顺序切换为 `systemd` 托管：<br>1. 停止残留前台进程：`pkill -f "uvicorn app.main:app" \|\| true`，并用 `ss -ltnp \| grep 8001` 确认端口已释放；<br>2. 核对 `/etc/systemd/system/civs.service` 中 `User/Group` 为 `root` 且路径均为 `/civs`；<br>3. 重载并启动：`sudo systemctl daemon-reload && sudo systemctl enable --now civs`；<br>4. 执行 `sudo systemctl status civs --no-pager`，确认状态为 **`active (running)`** 后即可安全关闭 SSH |
| `tar` 解压提示 `ignoring unknown extended header keyword 'SCHILY.fflags'` | Windows `bsdtar` 打包带入了 BSD 文件标志扩展头，Linux `GNU tar` 不识别并自动跳过 | **无任何影响**，可安全忽略；若想消除提示，可在 Linux 解压时加 `--warning=no-unknown-keyword` |
| `offline-install.sh` 报 `PaddleOCR ...失败` 且出现 `Illegal instruction` / `SIGILL` / `SelfAttentionFusePass` | PaddleOCR 2.10 写死 `switch_ir_optim(True)`；部分麒麟/VM CPU 在 IR 融合时非法指令；**SIGILL 直接杀进程**，旧脚本“先默认再降级”跑不到第二步 | 使用已修复的 `deploy/install-ocr-offline.sh`（首次冒烟即关 MKLDNN/IR）；或手动：`FLAGS_use_mkldnn=0 FLAGS_enable_mkldnn=0 FLAGS_enable_ir_optim=0 PADDLE_OCR_DISABLE_MKLDNN=1 backend/.venv/bin/python scripts/ocr_smoke_test.py --root /civs`；确认 `ocr_qr.py` 含 `_apply_paddle_cpu_safety_env` / `_install_paddle_cpu_safety_patch` |
| `offline-install.sh` 报 `PaddleOCR 离线栈安装或冒烟测试失败`（无 SIGILL） | 常见原因：CPU 无 AVX、缺少/损坏 `backend/vendor/paddleocr` 模型、wheel 版本不匹配、或系统缺 `libgomp.so.1` 且未触发预加载 | 执行带安全环境变量的 `ocr_smoke_test.py` 查看 `[ocr-smoke] FAIL ...`；若确无 AVX，可在 `.env` 配置 `OCR_ENGINE_PREFERENCE=rapidocr` 回退至 RapidOCR |
| `offline-install.sh` 报 `当前系统 glibc 为 2.17，低于离线包最低要求 2.27` | 服务器为 CentOS 7 等旧发行版，`scipy-1.17.1` 需要 `manylinux_2_27` | 更换至 `glibc >= 2.27` 的 Linux（Rocky/RHEL 8+、Kylin V10 SP2+、openEuler 20.03+、Ubuntu 18.04+、Debian 10+） |
| OCR 冒烟失败或提示 `Your machine doesn't support AVX` | PaddlePaddle 2.6.2 要求 CPU 支持 AVX | 运行 `grep -c -w avx /proc/cpuinfo`；虚拟机需在宿主机开启 AVX 直通。若确无 AVX，后端会自动降级，扫描页无法产出 `verified` 结论 |
| 报错 `libgomp.so.1: cannot open shared object file` | 最小化系统未装 `libgomp` 且包内文件丢失或权限不可读 | 确认 `/civs/backend/vendor/syslibs/x86_64/libgomp.so.1` 存在且可读；检查 `latest.txt` 中 `doctor.py` 对 `libgomp` 的输出 |
| 报错 `libGL.so.1` 或 `libglib-2.0.so.0` 缺失 | 个别极简镜像缺少基础 glib | 本包使用 `opencv-python-headless`，一般不需 OpenGL/X11；如提示缺 `glib2`，通过内网 yum/apt 源安装 `glib2` / `libglib2.0-0` |
| `/api/v1/health` 返回 `503 database_unavailable` | MySQL 未启动、网络不通、账号密码或库名错误 | 检查 `.env` 中 `DATABASE_URL`，执行 `mysql -h <host> -P 3306 -u <user> -p -e "SELECT 1"` 验证连通性；临时单机排障可切 SQLite |
| 启动提示端口 `8001` 被其他进程占用 | 非本项目进程占用端口 | `ss -ltnp \| grep 8001` 定位占用进程并停止，或在 `.env` 中修改 `PORT=8002`（同步更新 Nginx `proxy_pass`） |
| 页面字体未生效或 PDF 预览报错 `Failed to fetch dynamically imported module` | 前置 Nginx 未配置 `.woff2`/`.mjs` MIME 类型或 `root` 路径错误 | 核对第七节 Nginx 配置中的 `/fonts/`、`\.mjs$`、`/tesseract/` 块，并在浏览器 Network 面板确认 `Content-Type` |
| 大体积 PDF 上传报 `413` 或长合同比对报 `504 Gateway Time-out` | Nginx 上传上限或代理超时小于后端设置 | 确认 Nginx 中 `client_max_body_size 100m;`、`proxy_read_timeout 540s;`、`proxy_send_timeout 540s;` 与后端 `COMPARE_TASK_TIMEOUT_SECONDS=480` 对齐 |
| 打开 `/docs`（Swagger UI）白屏 | FastAPI 默认 Swagger UI 引用公网 CDN（`cdn.jsdelivr.net`） | 属于开发接口文档页，**完全不影响**业务前端与 `/api/v1/*` 接口离线运行；离线环境无需访问 `/docs` |
| 离线环境执行 `./start.sh` 时仍试图运行 `npm ci` | `.env` 未设置 `OFFLINE_MODE=1` 且机器恰巧装了 Node 22 | 在 `/civs/.env` 显式写入 `OFFLINE_MODE=1` 和 `SKIP_BUILD=1` 后重启 |
| 需要把故障现场带回定位 | — | 导出 `/civs/.data/diagnostics/latest.txt` 与 `/civs/.data/diagnostics/server.log`（密钥已自动脱敏） |