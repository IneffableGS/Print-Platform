"""PaddleOCR 2.10 写死 switch_ir_optim(True)，无对应指令集的 CPU 会 SIGILL。"""

import os

from app.services.pdf_compare.ocr_qr import (
    _apply_paddle_cpu_safety_env,
    _disable_hardcoded_ir_optim,
)


def test_safety_env_disables_mkldnn_and_ir_optim(monkeypatch):
    monkeypatch.setenv("FLAGS_use_mkldnn", "1")
    monkeypatch.setenv("FLAGS_enable_mkldnn", "1")
    monkeypatch.setenv("FLAGS_enable_ir_optim", "1")
    _apply_paddle_cpu_safety_env()
    assert os.environ["FLAGS_use_mkldnn"] == "0"
    assert os.environ["FLAGS_enable_mkldnn"] == "0"
    assert os.environ["FLAGS_enable_ir_optim"] == "0"


def test_hardcoded_ir_optim_true_is_forced_off():
    class Config:
        def switch_ir_optim(self, enable: bool) -> bool:
            self.enabled = enable
            return enable

    _disable_hardcoded_ir_optim(Config)
    cfg = Config()
    cfg.switch_ir_optim(True)
    assert cfg.enabled is False
