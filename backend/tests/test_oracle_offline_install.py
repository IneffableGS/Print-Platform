import hashlib
import importlib.util
import subprocess
from pathlib import Path
from unittest.mock import Mock

import pytest


SCRIPT = Path(__file__).resolve().parents[2] / "deploy/install-oracle-thick.py"
SPEC = importlib.util.spec_from_file_location("install_oracle_thick", SCRIPT)
installer = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(installer)


def archive_fixture(tmp_path):
    archive = tmp_path / "instantclient-basic-linux.x64-19.33.0.0.0dbru.zip"
    archive.write_bytes(b"test archive")
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    archive.with_name(archive.name + ".sha256").write_text(f"{digest}  {archive.name}\n")
    return archive


def test_checked_archive_rejects_corruption(tmp_path):
    archive = archive_fixture(tmp_path)
    assert installer.verify_archive(archive) == "33"
    archive.write_bytes(b"damaged")
    with pytest.raises(ValueError, match="SHA256"):
        installer.verify_archive(archive)


@pytest.mark.parametrize("failure", ["", "dependency", "load"])
def test_enables_thick_only_after_native_load_and_restores_loader_on_failure(
    tmp_path, monkeypatch, failure,
):
    archive = archive_fixture(tmp_path)
    env_file = tmp_path / ".env"
    original = b"ORACLE_PASSWORD='example value'\nORACLE_CLIENT_MODE=thin\nexport ORACLE_CLIENT_MODE=thin\n"
    env_file.write_bytes(original)
    oracle_root = tmp_path / "oracle"
    client = oracle_root / "instantclient_19_33"
    client.mkdir(parents=True)
    (client / "libclntsh.so.19.1").touch()
    loader = tmp_path / "oracle.conf"
    loader.write_text("/previous/client\n")
    python = tmp_path / "backend/.venv/bin/python"
    python.parent.mkdir(parents=True)
    python.touch()
    monkeypatch.setattr(installer.os, "chown", Mock(), raising=False)

    def run(args, **kwargs):
        if args[0] == "ldd":
            return subprocess.CompletedProcess(
                args, 0, "libaio.so.1 => not found\n" if failure == "dependency" else ""
            )
        if args[0] == str(python):
            assert env_file.read_bytes() == original
            assert str(client) in loader.read_text()
            if failure == "load":
                raise subprocess.CalledProcessError(1, args)
        return subprocess.CompletedProcess(args, 0)

    monkeypatch.setattr(installer.subprocess, "run", run)
    if failure:
        with pytest.raises((ValueError, subprocess.CalledProcessError)):
            installer.install(tmp_path, archive, oracle_root, loader)
        assert env_file.read_bytes() == original
        assert loader.read_text() == "/previous/client\n"
    else:
        installer.install(tmp_path, archive, oracle_root, loader)
        assert env_file.read_bytes() == (
            b"ORACLE_PASSWORD='example value'\nORACLE_CLIENT_MODE=thick\nORACLE_LIB_DIR=\n"
        )
