"""PaddleOCR 在目标机器上不可用时必须降级，而不是让进程退出。"""

from __future__ import annotations

import importlib.abc
import sys
from pathlib import Path

import pytest

import app.services.pdf_compare.ocr_qr as ocr_qr


class _ExitOnImport(importlib.abc.MetaPathFinder):
    """模拟 paddle 在不支持 AVX 的 CPU 上 import 时执行 sys.exit(1)。"""

    def find_spec(self, fullname, path, target=None):
        if fullname == "paddleocr":
            raise SystemExit(1)
        return None


@pytest.fixture()
def clean_ocr_state(monkeypatch):
    monkeypatch.setattr(ocr_qr, "_OCR", None)
    monkeypatch.setattr(ocr_qr, "_OCR_ERROR", "")
    monkeypatch.delitem(sys.modules, "paddleocr", raising=False)
    fake = Path("fake-model-dir")
    monkeypatch.setattr(ocr_qr, "_find_local_paddle_models", lambda: (fake, fake, fake, fake))
    yield


def test_paddle_import_sys_exit_does_not_kill_process_and_falls_back(clean_ocr_state, monkeypatch):
    finder = _ExitOnImport()
    monkeypatch.setattr(sys, "meta_path", [finder, *sys.meta_path])
    sentinel = object()
    monkeypatch.setattr(ocr_qr, "_try_rapidocr_fallback", lambda: sentinel)

    engine = ocr_qr._ocr_engine()

    assert engine is sentinel


def test_paddle_import_sys_exit_without_fallback_reports_error(clean_ocr_state, monkeypatch):
    finder = _ExitOnImport()
    monkeypatch.setattr(sys, "meta_path", [finder, *sys.meta_path])
    monkeypatch.setattr(ocr_qr, "_try_rapidocr_fallback", lambda: None)

    assert ocr_qr._ocr_engine() is None
    assert "SystemExit" in ocr_qr._OCR_ERROR


def test_preload_bundled_libs_is_noop_off_linux(monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    # 不应抛异常，也不应尝试加载任何库
    ocr_qr._preload_bundled_runtime_libs()


@pytest.mark.skipif(sys.platform != "win32", reason="Windows working-set counter")
def test_compare_worker_reports_rss_for_recycling():
    from app.services.pdf_compare_store import _current_rss_mb

    assert _current_rss_mb() > 0


@pytest.mark.parametrize("fail", [False, True])
def test_rapidocr_arena_preserves_options_and_restores_factory(monkeypatch, fail):
    from types import SimpleNamespace

    module = "rapidocr_onnxruntime.utils.infer_engine"

    class Session:
        @staticmethod
        def _init_sess_opts(config):
            return SimpleNamespace(enable_cpu_mem_arena=False, threads=config["threads"])

    factory = vars(Session)["_init_sess_opts"]
    monkeypatch.setitem(sys.modules, module, SimpleNamespace(OrtInferSession=Session))
    monkeypatch.setattr(sys, "platform", "win32")

    def create(threads):
        options = Session._init_sess_opts({"threads": threads})
        assert options.enable_cpu_mem_arena and options.threads == 4
        if fail:
            raise TypeError("unsupported constructor")
        return options

    create.__module__ = "rapidocr_onnxruntime.main"
    if fail:
        with pytest.raises(TypeError, match="unsupported constructor"):
            ocr_qr._new_rapidocr(create, {"threads": 4})
    else:
        assert ocr_qr._new_rapidocr(create, {"threads": 4}).threads == 4
    assert vars(Session)["_init_sess_opts"] is factory
