#!/usr/bin/env python3
"""Build a self-contained air-gapped Linux x86_64 deployment tarball + SHA256."""
from __future__ import annotations

import hashlib
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tarfile
import tomllib

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "dist-offline"
STAGE_NAME = "print-platform-offline"
STAGE_DIR = OUT_DIR / STAGE_NAME
ARCHIVE_NAME = "print-platform-linux-x86_64-offline.tar.gz"
ARCHIVE_PATH = OUT_DIR / ARCHIVE_NAME

EXTERNAL_CDN_PATTERNS = (
    r"fonts\.googleapis\.com",
    r"fonts\.gstatic\.com",
    r"cdn\.jsdelivr\.net",
    r"fontsapi\.zeoseven\.com",
    r"unpkg\.com",
    r"cdnjs\.cloudflare\.com",
)


def _to_lf(path: pathlib.Path) -> None:
    data = path.read_bytes()
    normalized = data.replace(b"\r\n", b"\n")
    if normalized != data:
        path.write_bytes(normalized)


def _verify_dist() -> None:
    dist_dir = ROOT / "dist"
    required = [
        dist_dir / "index.html",
        dist_dir / "fonts" / "fonts.css",
        dist_dir / "fonts" / "huiwen-mincho" / "result.css",
        dist_dir / "fonts" / "genwanmin2" / "result.css",
        dist_dir / "pdfjs" / "pdf.worker.min.mjs",
        dist_dir / "tesseract" / "worker.min.js",
        dist_dir / "tesseract" / "lang-data" / "chi_sim.traineddata.gz",
        dist_dir / "tesseract" / "lang-data" / "eng.traineddata.gz",
    ]
    for req in required:
        if not req.is_file():
            raise RuntimeError(f"Missing required dist asset: {req}")

    html = (dist_dir / "index.html").read_text(encoding="utf-8")
    for pat in EXTERNAL_CDN_PATTERNS:
        if re.search(pat, html):
            raise RuntimeError(f"dist/index.html still references external CDN: {pat}")

    for css_file in (dist_dir / "fonts").rglob("*.css"):
        txt = css_file.read_text(encoding="utf-8")
        if re.search(r"url\(['\"\s]*https?://", txt):
            raise RuntimeError(f"External URL found in {css_file}")


def _copy_tree(src: pathlib.Path, dst: pathlib.Path, *, ignore_names: set[str] | None = None) -> None:
    ignore_names = ignore_names or set()

    def _ignore(_dir: str, names: list[str]) -> set[str]:
        return {n for n in names if n in ignore_names}

    shutil.copytree(src, dst, ignore=_ignore, dirs_exist_ok=True)


def _dedupe_wheels(wheels_dir: pathlib.Path) -> int:
    """Keep all unique wheel files; verify required wheels exist."""
    whls = sorted(wheels_dir.glob("*.whl"))
    if not whls:
        raise RuntimeError(f"No .whl files found in {wheels_dir}")
    return len(whls)


def _sha256(path: pathlib.Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _write_release_metadata(wheel_count: int) -> str:
    backend = tomllib.loads((STAGE_DIR / "backend" / "pyproject.toml").read_text(encoding="utf-8"))
    frontend_version = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))["version"]
    version = backend["project"]["version"]
    if version != frontend_version:
        raise RuntimeError(f"Backend and frontend versions differ: {version} / {frontend_version}")
    entries = [
        f"{_sha256(path)}  {path.relative_to(STAGE_DIR).as_posix()}\n"
        for path in sorted(STAGE_DIR.rglob("*")) if path.is_file()
    ]
    payload_id = hashlib.sha256("".join(entries).encode("utf-8")).hexdigest()
    release = {
        "applicationVersion": version,
        "bundleVersion": f"{version}+{payload_id[:12]}",
        "payloadSha256": payload_id,
        "platform": "linux-x86_64",
        "pythonVersion": "3.11.18",
        "wheelCount": wheel_count,
    }
    metadata = STAGE_DIR / "RELEASE.json"
    metadata.write_bytes((json.dumps(release, indent=2) + "\n").encode("utf-8"))
    entries.append(f"{_sha256(metadata)}  RELEASE.json\n")
    (STAGE_DIR / "SHA256SUMS").write_bytes("".join(entries).encode("utf-8"))
    return release["bundleVersion"]


OCR_MODEL_FILES = (
    "det/inference.pdmodel",
    "det/inference.pdiparams",
    "rec/inference.pdmodel",
    "rec/inference.pdiparams",
    "cls/inference.pdmodel",
    "cls/inference.pdiparams",
    "ppocr_keys_v1.txt",
)
# 离线 OCR 栈必须出现的 wheel（前缀，规范化为小写 + 下划线）
OCR_REQUIRED_WHEELS = (
    "paddlepaddle-",
    "paddleocr-",
    "protobuf-",
    "scipy-",
    "scikit_image-",
    "shapely-",
    "pyclipper-",
    "lmdb-",
    "albumentations-",
    "opencv_python_headless-",
)


def _verify_ocr_assets(wheels_dir: pathlib.Path) -> None:
    """OCR 模型与 wheel 缺失时直接中止打包，避免产出“装上就缺 OCR”的离线包。"""
    model_dir = ROOT / "backend" / "vendor" / "paddleocr"
    missing_models = [n for n in OCR_MODEL_FILES if not (model_dir / n).is_file()]
    if missing_models:
        raise RuntimeError(f"OCR 模型缺失（{model_dir}）: {missing_models}")
    names = [w.name.lower() for w in wheels_dir.glob("*.whl")]  # wheel 文件名已把 - 规范化为 _
    missing_wheels = [p for p in OCR_REQUIRED_WHEELS if not any(n.startswith(p) for n in names)]
    if missing_wheels:
        raise RuntimeError(f"OCR 依赖 wheel 缺失（{wheels_dir}）: {missing_wheels}")
    gomp = ROOT / "backend" / "vendor" / "syslibs" / "x86_64" / "libgomp.so.1"
    if not gomp.is_file():
        raise RuntimeError(
            f"缺少自带运行库 {gomp}（paddle 需要 libgomp.so.1，最小化 Linux 服务器常缺；"
            "可从 Rocky 8 的 libgomp RPM 中提取 usr/lib64/libgomp.so.1.0.0 并改名放入）"
        )
    for req in ("deploy/ocr-requirements-linux.txt", "deploy/install-ocr-offline.sh", "scripts/ocr_smoke_test.py"):
        if not (ROOT / req).is_file():
            raise RuntimeError(f"缺少 OCR 安装文件: {req}")


def main() -> int:
    skip_npm_build = "--skip-build" in sys.argv
    if not skip_npm_build:
        print("==> Running npm run build ...")
        npm_cmd = "npm.cmd" if os.name == "nt" else "npm"
        subprocess.run([npm_cmd, "run", "build"], cwd=ROOT, check=True)

    print("==> Verifying dist/ assets and zero external CDN links ...")
    _verify_dist()

    if STAGE_DIR.exists():
        shutil.rmtree(STAGE_DIR)
    STAGE_DIR.mkdir(parents=True, exist_ok=True)

    print("==> Staging offline bundle files ...")
    _copy_tree(ROOT / "dist", STAGE_DIR / "dist")

    for directory in ("app", "alembic", "vendor/paddleocr", "vendor/syslibs"):
        _copy_tree(ROOT / "backend" / directory, STAGE_DIR / "backend" / directory,
                   ignore_names={"__pycache__", ".env"})
    for filename in ("pyproject.toml", "alembic.ini"):
        shutil.copy2(ROOT / "backend" / filename, STAGE_DIR / "backend" / filename)
    # Ensure wheels are in backend/vendor/wheels
    wheel_src = ROOT / "backend" / "vendor" / "wheels"
    if not any(wheel_src.glob("*.whl")):
        wheel_src = ROOT / "offline_wheels"
    wheel_dst = STAGE_DIR / "backend" / "vendor" / "wheels"
    wheel_dst.mkdir(parents=True, exist_ok=True)
    for whl in wheel_src.glob("*.whl"):
        shutil.copy2(whl, wheel_dst / whl.name)
    whl_count = _dedupe_wheels(wheel_dst)
    print(f"    Staged {whl_count} Python wheels into backend/vendor/wheels/")
    _verify_ocr_assets(wheel_dst)
    print("    OCR models + wheels verified (backend/vendor/paddleocr is copied with backend/)")

    # Bundled Python 3.11 Linux archive
    py_tar = ROOT / "offline_wheels" / "python-3.11.18-linux-x86_64.tar.gz"
    if not py_tar.is_file():
        raise RuntimeError(f"Missing bundled Python archive: {py_tar}")
    (STAGE_DIR / "vendor").mkdir(parents=True, exist_ok=True)
    shutil.copy2(py_tar, STAGE_DIR / "vendor" / py_tar.name)

    # Docs (SQL + offline guide)
    (STAGE_DIR / "docs").mkdir(parents=True, exist_ok=True)
    for doc_name in (
        "mysql-schema.sql",
        "mysql-migration-v2.sql",
        "mysql-migration-v2-rollback.sql",
        "DEPLOY_OFFLINE_LINUX.md",
        "architecture.md",
        "batch-s3-layout.md",
        "ai-base-scene-prompts.md",
        "ai-matrix-audit.md",
    ):
        src_doc = ROOT / "docs" / doc_name
        if src_doc.is_file():
            shutil.copy2(src_doc, STAGE_DIR / "docs" / doc_name)
    shutil.copy2(ROOT / "docs" / "DEPLOY_OFFLINE_LINUX.md", STAGE_DIR / "DEPLOY_OFFLINE_LINUX.md")

    # Scripts
    (STAGE_DIR / "scripts").mkdir(parents=True, exist_ok=True)
    for sc in ("doctor.py", "doctor_diagnose.py", "migrate_sqlite_to_mysql.py", "ocr_smoke_test.py"):
        shutil.copy2(ROOT / "scripts" / sc, STAGE_DIR / "scripts" / sc)

    # Deploy & root files
    _copy_tree(ROOT / "deploy", STAGE_DIR / "deploy", ignore_names={".env"})
    shutil.copy2(ROOT / "start.sh", STAGE_DIR / "start.sh")
    shutil.copy2(ROOT / ".env.example", STAGE_DIR / ".env.example")

    # Normalize the packaged scripts independently of the source checkout.
    for sh in [
        STAGE_DIR / "start.sh",
        *STAGE_DIR.glob("deploy/*.sh"),
    ]:
        if sh.is_file():
            _to_lf(sh)

    version = _write_release_metadata(whl_count)
    print(f"==> Creating {ARCHIVE_PATH} ...")
    def _tar_filter(info: tarfile.TarInfo) -> tarfile.TarInfo:
        if info.name.endswith(".sh"):
            info.mode = 0o755
        return info

    temporary_archive = ARCHIVE_PATH.with_suffix(".tmp")
    with tarfile.open(temporary_archive, "w:gz", compresslevel=6) as tf:
        tf.add(STAGE_DIR, arcname=STAGE_NAME, filter=_tar_filter)
    digest = _sha256(temporary_archive)
    temporary_archive.replace(ARCHIVE_PATH)

    sha_file = OUT_DIR / f"{ARCHIVE_NAME}.sha256"
    sha_file.write_bytes(f"{digest}  {ARCHIVE_NAME}\n".encode("utf-8"))

    size_mb = ARCHIVE_PATH.stat().st_size / 1024 / 1024
    print(f"==> Bundle ready: {ARCHIVE_PATH} ({size_mb:.2f} MB)")
    print(f"==> SHA256: {digest}")
    print(f"==> Version: {version}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
