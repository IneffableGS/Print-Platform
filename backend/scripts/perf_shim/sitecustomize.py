"""Benchmark-only shim: make os.cpu_count() report the emulated core budget.

Loaded only when ``scripts/perf_e2e.py`` puts this directory on PYTHONPATH and sets
``PERF_EMULATED_CPUS``. Windows CPU affinity (Job Object) already pins the process tree to
N logical cores; this keeps Python-level sizing decisions (thread pools, warm slots) honest
as they would be on a real N-core host. Never imported by the production service.
"""

import os

_raw = (os.environ.get("PERF_EMULATED_CPUS") or "").strip()
if _raw.isdigit() and int(_raw) > 0:
    _n = int(_raw)
    os.cpu_count = lambda: _n  # type: ignore[assignment]
    try:
        import multiprocessing as _mp

        _mp.cpu_count = lambda: _n  # type: ignore[assignment]
    except Exception:
        pass
