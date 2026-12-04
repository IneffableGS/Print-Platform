#!/usr/bin/env bash
# 离线安装 PaddleOCR 运行栈并做冒烟测试。
# 用法：deploy/install-ocr-offline.sh <venv-python> <wheel-dir> [project-root]
# 退出码：0 = 可用；非 0 = 失败（调用方自行决定是否中止）。
set -uo pipefail

VENV_PY="${1:?用法: install-ocr-offline.sh <venv-python> <wheel-dir> [project-root]}"
WHEEL_DIR="${2:?缺少 wheel 目录}"
ROOT="${3:-$(cd "$(dirname "$0")/.." && pwd)}"
REQ="$ROOT/deploy/ocr-requirements-linux.txt"
SMOKE="$ROOT/scripts/ocr_smoke_test.py"

if [ ! -f "$REQ" ]; then
  echo "[ocr] 缺少 $REQ"
  exit 10
fi
if ! compgen -G "$WHEEL_DIR/paddlepaddle*.whl" > /dev/null || ! compgen -G "$WHEEL_DIR/paddleocr*.whl" > /dev/null; then
  echo "[ocr] 离线 wheel 目录缺少 paddlepaddle / paddleocr，无法安装 OCR 栈：$WHEEL_DIR"
  exit 11
fi
if [ ! -f "$ROOT/backend/vendor/paddleocr/rec/inference.pdiparams" ]; then
  echo "[ocr] 缺少 OCR 模型 backend/vendor/paddleocr，离线包不完整"
  exit 12
fi

# paddle 的 libdnnl/libpaddle 依赖系统 libgomp.so.1，最小化 Rocky/CentOS 常缺它。
# 离线包自带 backend/vendor/syslibs/<arch>/libgomp.so.1，后端在加载 paddle 前会自动预加载（见 ocr_qr.py），
# 因此无需 root、无需联网安装系统库。
BUNDLED_GOMP="$ROOT/backend/vendor/syslibs/$(uname -m)/libgomp.so.1"
if [ ! -f "$BUNDLED_GOMP" ] && command -v ldconfig >/dev/null 2>&1 && ! ldconfig -p 2>/dev/null | grep -q 'libgomp\.so\.1'; then
  echo "[ocr] 离线包缺少 $BUNDLED_GOMP 且系统无 libgomp.so.1，paddle 将无法加载"
  exit 15
fi
# CPU 必须支持 AVX（x86_64 服务器基本都满足；部分老虚拟化环境需在宿主机开启 AVX 直通）。
if [ -r /proc/cpuinfo ] && ! grep -qm1 -w avx /proc/cpuinfo; then
  echo "[ocr] 警告：当前 CPU 未报告 AVX 指令集，paddlepaddle 2.6.2 可能无法导入。"
fi

echo "[ocr] 离线安装 PaddleOCR 运行栈（--no-index --no-deps，固定版本清单 $REQ）"
if ! "$VENV_PY" -m pip install --no-index --no-deps --find-links "$WHEEL_DIR" -r "$REQ"; then
  echo "[ocr] pip 安装失败"
  exit 13
fi

echo "[ocr] 运行 OCR 冒烟测试（屏蔽用户缓存与网络）"
if ! "$VENV_PY" "$SMOKE" --root "$ROOT"; then
  echo "[ocr] 冒烟测试失败：PaddleOCR 在本机不可用"
  exit 14
fi
echo "[ocr] PaddleOCR 离线栈就绪"
