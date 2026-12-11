#!/usr/bin/env bash
# 离线部署验证脚本：校验 Python 依赖、健康接口、零外网引用、自托管字体与离线 OCR/PDF 资源
set -euo pipefail

BASE_URL="${1:-http://127.0.0.1:8011}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
VENV_PY="$ROOT/backend/.venv/bin/python"
if [ ! -x "$VENV_PY" ]; then
  VENV_PY="$(command -v python3)"
fi

"$VENV_PY" - "$BASE_URL" <<'PY'
import re
import sys
import time
import urllib.request
from urllib.error import HTTPError, URLError

base = sys.argv[1].rstrip("/")

def fetch(path: str):
    req = urllib.request.Request(f"{base}{path}")
    with urllib.request.urlopen(req, timeout=10) as resp:
        return resp.status, dict(resp.headers.items()), resp.read()

# 1. 健康检查
health_path = "/api/v1/health"
startup_wait = 120
deadline = time.monotonic() + startup_wait
waiting = False
while True:
    try:
        status, _hdrs, body = fetch(health_path)
        break
    except HTTPError as exc:
        sys.exit(f"[FAIL] {health_path} -> HTTP {exc.code}")
    except URLError as exc:
        if not isinstance(exc.reason, ConnectionRefusedError):
            sys.exit(f"[FAIL] {health_path} -> {exc.reason}")
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            sys.exit(
                f"[FAIL] {health_path} -> 等待 {startup_wait} 秒后仍被拒绝连接。"
                "请核对监听地址和端口，并查看 .data/diagnostics/server.log 和服务日志。"
            )
        if not waiting:
            print(f"[WAIT] {health_path} -> 连接被拒绝，等待 API 启动（最多 {startup_wait} 秒）", flush=True)
            waiting = True
        time.sleep(min(2, remaining))
assert status == 200, f"/api/v1/health status={status}"
print(f"[PASS] /api/v1/health -> {status} {body.decode('utf-8', errors='replace')[:120]}")

# 2. 首页零外网 CDN 校验
status, _hdrs, html_bytes = fetch("/")
assert status == 200, f"/ status={status}"
html = html_bytes.decode("utf-8")
ext_urls = re.findall(r"https?://[^\s\"'<>]+", html)
assert not ext_urls, f"index.html contains external URLs: {ext_urls}"
assert "/fonts/fonts.css" in html, "index.html missing /fonts/fonts.css"
print("[PASS] / -> 200 OK, zero external CDN links")

# 3. 字体 CSS 与 7 套字体样本 WOFF2 校验
status, _hdrs, css_bytes = fetch("/fonts/fonts.css")
assert status == 200, f"/fonts/fonts.css status={status}"
css_text = css_bytes.decode("utf-8")
sub_imports = re.findall(r'@import\s+["\']\.\/([^"\']+)["\']', css_text)
assert len(sub_imports) >= 7, f"expected >=7 font imports, got {sub_imports}"

for sub in sub_imports:
    s_status, _s_hdrs, sub_bytes = fetch(f"/fonts/{sub}")
    assert s_status == 200, f"/fonts/{sub} status={s_status}"
    sub_css = sub_bytes.decode("utf-8")
    assert not re.findall(r"url\(['\"\s]*https?://", sub_css), f"external URL in /fonts/{sub}"
    woff2s = re.findall(r"url\(['\"]?\.\/([^'\")]+\.woff2)['\"]?\)", sub_css)
    assert woff2s, f"no woff2 in /fonts/{sub}"
    sub_dir = sub.rsplit("/", 1)[0]
    sample_url = f"/fonts/{sub_dir}/{woff2s[0]}"
    w_status, w_hdrs, w_bytes = fetch(sample_url)
    assert w_status == 200 and len(w_bytes) > 100, f"{sample_url} failed: {w_status}"
    print(f"[PASS] /fonts/{sub} -> 200 ({len(woff2s)} slices, sample={len(w_bytes)}B)")

# 4. PDF.js & Tesseract 离线资源校验
for asset in (
    "/pdfjs/pdf.worker.min.mjs",
    "/tesseract/worker.min.js",
    "/tesseract/core/tesseract-core-simd-lstm.wasm.js",
    "/tesseract/lang-data/chi_sim.traineddata.gz",
    "/tesseract/lang-data/eng.traineddata.gz",
):
    a_status, a_hdrs, a_bytes = fetch(asset)
    assert a_status == 200 and len(a_bytes) > 100, f"{asset} failed: {a_status}"
    print(f"[PASS] {asset} -> 200 ({len(a_bytes)} bytes)")

print("OFFLINE_VERIFY_ALL_PASSED")
PY
