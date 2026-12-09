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

RAPID_REQ="$ROOT/deploy/rapidocr-requirements-linux.txt"
HAS_RAPID_WHEELS=0
if [ -f "$RAPID_REQ" ] && compgen -G "$WHEEL_DIR/rapidocr_onnxruntime*.whl" > /dev/null && compgen -G "$WHEEL_DIR/onnxruntime*.whl" > /dev/null; then
  echo "[ocr] 离线安装 RapidOCR (ONNXRuntime) 兜底引擎（--no-index --no-deps）"
  if "$VENV_PY" -m pip install --no-index --no-deps --find-links "$WHEEL_DIR" -r "$RAPID_REQ"; then
    HAS_RAPID_WHEELS=1
  else
    echo "[ocr] 警告：RapidOCR 离线 wheel 安装失败，继续检测 PaddleOCR"
  fi
fi

mkdir -p "$ROOT/.data"
OCR_HINT_FILE="$ROOT/.data/ocr_runtime.env"
rm -f "$OCR_HINT_FILE"

echo "[ocr] 运行 OCR 冒烟测试（屏蔽用户缓存与网络，关闭会触发 SIGILL 的 IR 融合）"
# 麒麟等虚拟机在 PaddleOCR 写死的 switch_ir_optim(True) -> IRAttentionFusePass 上会收到 SIGILL。
# 安全开关必须出现在第一次启动里；SIGILL 会杀死进程，不能等 Python 捕获后再重试。
if FLAGS_use_mkldnn=0 FLAGS_enable_mkldnn=0 FLAGS_enable_ir_optim=0 PADDLE_OCR_DISABLE_MKLDNN=1 \
  "$VENV_PY" "$SMOKE" --root "$ROOT"; then
  cat > "$OCR_HINT_FILE" <<'EOF'
FLAGS_use_mkldnn=0
FLAGS_enable_mkldnn=0
FLAGS_enable_ir_optim=0
PADDLE_OCR_DISABLE_MKLDNN=1
EOF
  echo "[ocr] PaddleOCR 离线栈就绪（已关闭 MKLDNN / IR 图优化）"
  exit 0
fi

echo "[ocr] PaddleOCR 安全模式冒烟失败，再试一次并保留诊断..."
if FLAGS_use_mkldnn=0 FLAGS_enable_mkldnn=0 FLAGS_enable_ir_optim=0 PADDLE_OCR_DISABLE_MKLDNN=1 \
  "$VENV_PY" "$SMOKE" --root "$ROOT"; then
  cat > "$OCR_HINT_FILE" <<'EOF'
PADDLE_OCR_DISABLE_MKLDNN=1
FLAGS_use_mkldnn=0
FLAGS_enable_ir_optim=0
EOF
  echo "[ocr] PaddleOCR 在禁用 MKL-DNN/IR 优化后通过冒烟，已记录运行时参数至 $OCR_HINT_FILE"
  exit 0
fi

if [ "$HAS_RAPID_WHEELS" = "1" ]; then
  echo "[ocr] PaddleOCR 在当前 CPU 上不可用（触发 SIGILL/缺少 AVX），切换验证 RapidOCR (ONNXRuntime)..."
  if OCR_ENGINE_PREFERENCE=rapidocr "$VENV_PY" "$SMOKE" --root "$ROOT" --allow-rapidocr; then
    cat > "$OCR_HINT_FILE" <<'EOF'
OCR_ENGINE_PREFERENCE=rapidocr
EOF
    echo "[ocr] RapidOCR (ONNXRuntime) 离线冒烟通过！已记录 OCR_ENGINE_PREFERENCE=rapidocr 至 $OCR_HINT_FILE"
    exit 0
  fi
fi

echo "[ocr] 冒烟测试失败：PaddleOCR 与 RapidOCR 在本机均不可用"
exit 14
