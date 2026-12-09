"""OCR 冒烟测试：证明 PaddleOCR 引擎 + 项目自带模型在当前环境可离线运行。

用法：
    python scripts/ocr_smoke_test.py --root <项目根目录>

检查项（任一失败都以非 0 退出）：
  1. backend/vendor/paddleocr 下的 det / rec / cls / ppocr_keys_v1.txt 齐全；
  2. 引擎为 PaddleOCR（而不是回退到精度较低的 RapidOCR）；
  3. 在把 HOME / USERPROFILE 指向空目录的前提下仍能识别（不依赖 ~/.paddleocr 缓存、不联网）；
  4. 能识别出一段含数字的合成文本。
"""

from __future__ import annotations

import argparse
import os
import sys
import tempfile
from pathlib import Path

REQUIRED = (
    "det/inference.pdmodel",
    "det/inference.pdiparams",
    "rec/inference.pdmodel",
    "rec/inference.pdiparams",
    "cls/inference.pdmodel",
    "cls/inference.pdiparams",
    "ppocr_keys_v1.txt",
)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default=str(Path(__file__).resolve().parents[1]))
    parser.add_argument(
        "--allow-rapidocr",
        action="store_true",
        help="允许在无 AVX 虚拟机上验证 RapidOCR (ONNXRuntime) 离线引擎",
    )
    args = parser.parse_args()
    root = Path(args.root).resolve()
    vendor = root / "backend" / "vendor" / "paddleocr"

    missing = [name for name in REQUIRED if not (vendor / name).is_file()]
    if missing:
        print(f"[ocr-smoke] FAIL 缺少 OCR 模型文件（{vendor}）: {', '.join(missing)}")
        return 2

    # 屏蔽用户目录缓存与联网：必须只靠项目自带模型
    sandbox_home = tempfile.mkdtemp(prefix="ocr-smoke-home-")
    for key in ("HOME", "USERPROFILE"):
        os.environ[key] = sandbox_home
    for key in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"):
        os.environ[key] = "http://127.0.0.1:9"  # 任何联网尝试都会立即失败
    # 必须强制覆盖：PaddleOCR 2.10 写死 switch_ir_optim(True)，部分麒麟/VM CPU 会 SIGILL。
    os.environ["FLAGS_use_mkldnn"] = "0"
    os.environ["FLAGS_enable_mkldnn"] = "0"
    os.environ["FLAGS_enable_ir_optim"] = "0"
    os.environ.setdefault("PADDLE_OCR_DISABLE_MKLDNN", "1")

    sys.path.insert(0, str(root / "backend"))
    try:
        import cv2
        import numpy as np

        import app.services.pdf_compare.ocr_qr as ocr_qr

        # 在可能 import paddle 之前再写一遍，并打上 hardcode IR 补丁入口依赖的安全环境。
        ocr_qr._apply_paddle_cpu_safety_env()
    except Exception as exc:  # noqa: BLE001
        print(f"[ocr-smoke] FAIL 导入失败: {type(exc).__name__}: {exc}")
        return 3

    found = ocr_qr._find_local_paddle_models()
    if not found:
        print("[ocr-smoke] FAIL 项目未找到本地 PaddleOCR 模型（_find_local_paddle_models 为空）")
        return 4

    image = np.full((220, 760, 3), 255, np.uint8)
    cv2.putText(image, "Policy 20251204 Amount 100000.00", (20, 120), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (0, 0, 0), 2)
    try:
        units = ocr_qr._ocr_image(image, dpi=200)
        engine = type(ocr_qr._ocr_engine()).__name__
    except Exception as exc:  # noqa: BLE001
        print(f"[ocr-smoke] FAIL 识别阶段异常: {type(exc).__name__}: {exc}")
        return 5

    text = " ".join(str(u.get("text", "")) for u in units)
    compact = text.replace(" ", "")
    print(f"[ocr-smoke] engine={engine} text={text!r}")
    allowed_engines = {"PaddleOCR", "_RapidOCRAdapter"} if args.allow_rapidocr else {"PaddleOCR"}
    if engine not in allowed_engines:
        print(f"[ocr-smoke] FAIL 引擎不是 PaddleOCR（实际 {engine}，错误: {getattr(ocr_qr, '_OCR_ERROR', '')!r}）")
        return 6
    if "100000.00" not in compact and "10000000" not in compact:
        print("[ocr-smoke] FAIL 未识别出预期数字 100000.00")
        return 7

    print(f"[ocr-smoke] OK  {engine} 离线可用（未使用用户缓存、未联网）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
