# 离线部署验证报告

日期：2026-12-04　包：`dist-offline/print-platform-linux-x86_64-offline.tar.gz`（以 `.sha256` 文件为准）

验证环境：Windows ARM64 主机 + Docker Desktop 4.40（Docker 28.0.4）。目标架构 x86_64 的包通过 `--platform linux/amd64`（QEMU 用户态模拟）运行。

> **结论先行**：除“PaddleOCR 在真实 x86_64 CPU 上的推理”之外，离线部署链路均已验证。该项**未能在本机完成端到端验证**（原因见第三节），上线前需要在一台真实 x86_64 Linux 上执行一次 `./deploy/offline-install.sh`，其第 4 步会自动做 OCR 冒烟测试。

## 一、已验证（通过）

### 1. 无网 Linux 容器：解压 → 安装 → 启动 → 自检（2026-12-03 全流程；2026-12-04 复验到 OCR 冒烟前）

容器：`rockylinux:8`（amd64，glibc 2.28），`docker run --network none`。

| 步骤 | 结果 |
|---|---|
| 容器内主动连接 1.1.1.1:53 | 失败，确认容器无网络 |
| `tar -xzf` 解压到 `/opt/print-platform` | 通过 |
| `deploy/offline-install.sh` 第 1–4 步 | 通过：解压内置 Python 3.11.18，建 venv，`pip --no-index --no-build-isolation` 安装全部核心依赖 |
| 离线安装 OCR 栈（`deploy/install-ocr-offline.sh`，`--no-index --no-deps`，固定版本） | 通过：29 个 wheel 全部安装成功，无需联网 |
| `start.sh`（`OFFLINE_MODE=1 SKIP_BUILD=1`，SQLite） | 服务启动成功（12-03 验证；12-04 改动不涉及启动路径） |
| `deploy/offline-verify.sh` | `OFFLINE_VERIFY_ALL_PASSED`：健康检查 200；首页零外链；7 套字体 CSS 及样本 woff2 均 200；PDF.js worker、Tesseract worker/core/中英文语言包均 200 |

### 2. 本轮发现并修复的“离线机器上立即可用”缺陷

1. **`ocr` extra 在离线环境无法安装**：它会强制依赖 `opencv-python` 与 `opencv-contrib-python`（离线包不带，且与 headless 版同名模块冲突）。改为 `deploy/ocr-requirements-linux.txt` 固定清单、`--no-index --no-deps` 安装，不再走 extra。
2. **离线包没有 OCR 模型 / OCR wheel**：此前 PaddleOCR 只能依赖开发机 `~/.paddleocr` 缓存，换一台机器就会 `no-local-model`。现已把 PP-OCRv4 det/rec/cls 模型放入 `backend/vendor/paddleocr` 并随包分发；`build_offline_bundle.py` 在模型或关键 wheel 缺失时直接中止打包。
3. **最小化 Linux 缺 `libgomp.so.1` 导致 paddle 无法加载**（在 `rockylinux:8` 容器中实测复现：`libpaddle.so: libgomp.so.1: cannot open shared object file`）。现已把 Rocky 8 官方 RPM 中的 `libgomp.so.1` 随包携带（`backend/vendor/syslibs/x86_64/`），后端在加载 paddle 前自动预加载（系统有则用系统的），无需 root、无需联网装系统库。预加载后同一容器中 paddle 成功加载，问题消失。
4. **paddle 在不支持 AVX 的 CPU 上会在 import 阶段 `sys.exit(1)`**，而原代码只捕获 `Exception`，会让整个 API 进程退出。现已改为捕获 `SystemExit` 并降级到 RapidOCR，并补充单测（撤销修复时测试失败，恢复后通过）。
5. 清单与脚本：`install-ocr-offline.sh` 检测 CPU 是否报告 AVX、检测自带 libgomp；`ocr_smoke_test.py` 在屏蔽 `HOME/USERPROFILE` 与网络的前提下验证引擎为 PaddleOCR 且能识别数字；`doctor.py` 区分“系统库/自带库/都没有”。

### 3. 本机（Windows）全量测试

| 项 | 结果 |
|---|---|
| 后端 `pytest tests` | 214 通过，1 跳过（含新增 3 个 OCR 降级测试） |
| 前端 `npm run check` | typecheck 通过；42/42 测试通过；生产构建成功 |
| OCR 冒烟（屏蔽用户缓存与网络，仅用 `backend/vendor/paddleocr`） | 通过，引擎 PaddleOCR |

### 4. 静态检查

包内无 `.env`、数据库、密钥、`.venv`、`node_modules`、`.git`；`.env.example` 仅含占位符；全部 `.sh` 为 LF 且可执行，`bash -n` 语法检查通过；`dist/index.html` 零外链。

## 二、风险与未覆盖范围

- **PaddleOCR 在真实 x86_64 上的推理未做端到端验证**（见下节）。
- 仅在 Rocky Linux 8 amd64 容器（QEMU 模拟）中验证安装与启动；未在 Ubuntu/Debian 及真实物理机上验证。
- 服务器 CPU 必须支持 AVX（PaddlePaddle 2.6.2 的要求）。不满足时系统自动降级到 RapidOCR，扫描件/混合页比对不会得到 `verified` 结论。
- 离线验证使用 SQLite；MySQL 迁移与 ORM 在 2026-12-03 用真实 `mysql:8.0` 容器验证过，但没有以“离线包 + MySQL”组合做端到端。
- 未做浏览器端字体渲染截图比对。

## 三、为什么 OCR 推理没能在本机验证

本机是 ARM64，x86_64 容器靠 QEMU 用户态模拟：

- 模拟 CPU 的 `/proc/cpuinfo` 不含 `avx`，paddle 的 `avx_supported()` 判定失败。为排除这一点，验证时在容器内挂载了一份含 `avx avx2 fma` 标志的 `/proc/cpuinfo`，并设 `QEMU_CPU=max`。此后 paddle **成功加载并创建推理器**，但在推理器初始化的图优化阶段（`SelfAttentionFusePass`，纯 C++ 图匹配代码）触发 `SIGILL`（Illegal instruction）。
- 该崩溃发生在模拟器无法执行的指令上，**很可能是 QEMU 的限制**，但本轮没有能证实这一点：试图用不同 QEMU CPU 型号和 `ir_optim=False` 做对照实验时，Docker Desktop 因 C 盘空间不足而崩溃，之后无法重新启动，对照实验未能完成。
- 因此不能声称“OCR 推理已在 Linux 上验证”。已验证到的是：wheel 离线安装成功、模型文件齐全、`libpaddle.so` 在最小化 Rocky 8 上可加载（借助自带 libgomp）。

## 复现命令

```bash
# 真实 x86_64 Linux（推荐，覆盖 OCR）：
tar -xzf print-platform-linux-x86_64-offline.tar.gz -C /opt/print-platform --strip-components=1
cd /opt/print-platform && ./deploy/offline-install.sh     # 第 4 步会自动做 OCR 冒烟测试

# ARM 主机上的容器模拟（不能验证 OCR 推理，其余可验证）：
docker pull --platform linux/amd64 rockylinux:8
./deploy/offline-docker-verify.sh dist-offline/print-platform-linux-x86_64-offline.tar.gz rockylinux:8
```
