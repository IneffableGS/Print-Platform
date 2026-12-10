#!/usr/bin/env bash
# 在一台装有 Docker 的机器上，用 --network none 容器模拟“完全无网 Linux 服务器”，
# 验证离线包解压 -> offline-install.sh -> 启动 -> offline-verify.sh 全流程。
#
# 用法：
#   ./deploy/offline-docker-verify.sh dist-offline/print-platform-linux-x86_64-offline.tar.gz [基础镜像]
#
# 基础镜像必须已在本机存在（例如先 docker pull rockylinux:8 或 debian:12-slim），
# 容器内不会也无法访问网络。基础镜像需自带 bash、tar、gzip 及 glibc>=2.28。
#
# 重要限制（ARM 主机，如 Apple Silicon / Windows ARM）：
#   容器经 QEMU 用户态模拟 x86_64，模拟 CPU 的 /proc/cpuinfo 不含 avx，且 QEMU 不实现部分指令。
#   PaddlePaddle 2.6.2 在这种环境下会在导入阶段因“不支持 AVX”失败，或在推理初始化时 SIGILL。
#   这是模拟环境的限制，不代表离线包有问题；OCR 栈（offline-install.sh 第 4 步的冒烟测试）
#   必须在真实 x86_64 且支持 AVX 的 Linux 上验证。其余步骤（安装、启动、资源自检）在模拟下可正常验证。
set -euo pipefail

BUNDLE="${1:?用法: $0 <离线包.tar.gz> [基础镜像]}"
IMAGE="${2:-rockylinux:8}"
BUNDLE_ABS="$(cd "$(dirname "$BUNDLE")" && pwd)/$(basename "$BUNDLE")"

docker image inspect "$IMAGE" >/dev/null 2>&1 || {
  echo "错误：本机不存在镜像 $IMAGE，请先 docker pull --platform linux/amd64 $IMAGE（容器本身无网络）"
  exit 1
}

# --platform linux/amd64：离线包是 x86_64，在 ARM 主机上通过 QEMU 仿真运行，需 amd64 基础镜像
docker run --rm --pull never --platform linux/amd64 --network none \
  --tmpfs /opt/print-platform:exec,size=4g \
  -v "$BUNDLE_ABS:/pkg/bundle.tar.gz:ro" \
  "$IMAGE" bash -euo pipefail -c '
    mkdir -p /opt/print-platform
    tar -xzf /pkg/bundle.tar.gz -C /opt/print-platform --strip-components=1
    cd /opt/print-platform
    # 断言容器确实无网
    test "$(ls /sys/class/net)" = lo
    ./deploy/offline-install.sh
    export DATABASE_URL="sqlite+pysqlite:////opt/print-platform/.data/print_platform.db"
    export BATCH_SCHEDULE_ENABLED=false FILE_RETENTION_DAYS=0
    export MODEL_DISABLE_BUILTIN=1 MODEL_DOMAIN= MODEL_DOMAIN_AUDIT=
    OFFLINE_MODE=1 SKIP_BUILD=1 HOST_ADDRESS=127.0.0.1 PORT=8011 ./start.sh >/tmp/server.log 2>&1 &
    for i in $(seq 1 60); do
      backend/.venv/bin/python -c "import urllib.request;urllib.request.urlopen(\"http://127.0.0.1:8011/api/v1/health\",timeout=2)" 2>/dev/null && break
      sleep 2
    done
    ./deploy/offline-verify.sh http://127.0.0.1:8011 || { tail -n 80 /tmp/server.log; exit 1; }
    backend/.venv/bin/python - <<PY
import httpx
import pymupdf

def pdf(amount):
    with pymupdf.open() as document:
        document.new_page().insert_text((60, 72), f"Insurance test payment: {amount}.00")
        return document.tobytes()

with httpx.Client(base_url="http://127.0.0.1:8011", trust_env=False, timeout=120) as client:
    initial = client.post("/api/v1/pdf-compare/tasks", data={"documentType": "generic_doc", "llmEnabled": "false"},
                          files={"old_pdf": ("base.pdf", pdf(100)), "new_pdf": ("target.pdf", pdf(200))})
    initial.raise_for_status()
    task = initial.json()["data"]["task"]
    assert task["verdictCode"] == "HAS_DIFFERENCES" and task["summary"]["coverage"]["text"] == "verified", task
    assert any(diff["diffType"] == "numeric" for diff in task["diffs"]), task
    terminal = client.post("/api/v1/pdf/final-verifications", json={"compareTaskId": task["id"]})
    terminal.raise_for_status()
    result = terminal.json()["data"]["finalVerify"]
    assert result["verdict"] == "FAIL" and not result["aiUsed"], result
print("[PASS] PDF upload, numeric difference and persisted final verification")
PY
  '
echo "OFFLINE_DOCKER_VERIFY_PASSED"
