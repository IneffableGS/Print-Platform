"""End-to-end PDF comparison benchmark through the real HTTP API under a 4C/8G budget.

Starts the production FastAPI app (uvicorn) in a Windows Job Object that pins the whole
process tree (API + spawn compare workers) to N logical cores and caps total committed
memory, then submits the same real PDF pair N times through ``POST /api/v1/pdf-compare/tasks``
and polls until the task finishes. End-to-end time = client POST start -> client observes a
terminal task status. Everything (raw task JSON, server log, resource samples) is written to
``--out`` for independent review.

Usage (from ``backend``)::

    .\\.venv\\Scripts\\python.exe scripts/perf_e2e.py --old ..\\.data\\perf_samples\\old.pdf \\
        --new ..\\.data\\perf_samples\\new.pdf --runs 3 --label baseline
"""

from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import statistics
import subprocess
import sys
import threading
import time
from typing import Any

import httpx
import psutil

BACKEND = Path(__file__).resolve().parents[1]
SHIM_DIR = Path(__file__).resolve().parent / "perf_shim"


# ----------------------------------------------------------------------------- Job Object
class _IO_COUNTERS(ctypes.Structure):
    _fields_ = [(n, ctypes.c_ulonglong) for n in (
        "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
        "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]


class _BASIC_LIMIT(ctypes.Structure):
    _fields_ = [
        ("PerProcessUserTimeLimit", ctypes.c_longlong),
        ("PerJobUserTimeLimit", ctypes.c_longlong),
        ("LimitFlags", wintypes.DWORD),
        ("MinimumWorkingSetSize", ctypes.c_size_t),
        ("MaximumWorkingSetSize", ctypes.c_size_t),
        ("ActiveProcessLimit", wintypes.DWORD),
        ("Affinity", ctypes.c_size_t),
        ("PriorityClass", wintypes.DWORD),
        ("SchedulingClass", wintypes.DWORD),
    ]


class _EXT_LIMIT(ctypes.Structure):
    _fields_ = [
        ("BasicLimitInformation", _BASIC_LIMIT),
        ("IoInfo", _IO_COUNTERS),
        ("ProcessMemoryLimit", ctypes.c_size_t),
        ("JobMemoryLimit", ctypes.c_size_t),
        ("PeakProcessMemoryUsed", ctypes.c_size_t),
        ("PeakJobMemoryUsed", ctypes.c_size_t),
    ]


class _ACCOUNTING(ctypes.Structure):
    _fields_ = [
        ("TotalUserTime", ctypes.c_longlong),
        ("TotalKernelTime", ctypes.c_longlong),
        ("ThisPeriodTotalUserTime", ctypes.c_longlong),
        ("ThisPeriodTotalKernelTime", ctypes.c_longlong),
        ("TotalPageFaultCount", wintypes.DWORD),
        ("TotalProcesses", wintypes.DWORD),
        ("ActiveProcesses", wintypes.DWORD),
        ("TotalTerminatedProcesses", wintypes.DWORD),
    ]


_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_k32.CreateJobObjectW.restype = wintypes.HANDLE
_k32.OpenProcess.restype = wintypes.HANDLE
_JOB_EXT = 9
_JOB_ACCT = 1


class JobObject:
    def __init__(self, cpus: int, mem_bytes: int) -> None:
        self.h = _k32.CreateJobObjectW(None, None)
        if not self.h:
            raise OSError(ctypes.get_last_error(), "CreateJobObjectW failed")
        info = _EXT_LIMIT()
        info.BasicLimitInformation.LimitFlags = 0x10 | 0x200 | 0x2000  # AFFINITY|JOB_MEMORY|KILL_ON_CLOSE
        info.BasicLimitInformation.Affinity = (1 << cpus) - 1
        info.JobMemoryLimit = mem_bytes
        if not _k32.SetInformationJobObject(self.h, _JOB_EXT, ctypes.byref(info), ctypes.sizeof(info)):
            raise OSError(ctypes.get_last_error(), "SetInformationJobObject failed")

    def assign(self, pid: int) -> None:
        hp = _k32.OpenProcess(0x1F0FFF, False, pid)
        if not hp or not _k32.AssignProcessToJobObject(self.h, hp):
            raise OSError(ctypes.get_last_error(), "AssignProcessToJobObject failed")
        _k32.CloseHandle(hp)

    def peak_job_memory_mb(self) -> float:
        info = _EXT_LIMIT()
        _k32.QueryInformationJobObject(self.h, _JOB_EXT, ctypes.byref(info), ctypes.sizeof(info), None)
        return round(info.PeakJobMemoryUsed / 1048576.0, 1)

    def contains(self, pid: int) -> bool:
        handle = _k32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            raise OSError(ctypes.get_last_error(), "OpenProcess failed")
        try:
            member = wintypes.BOOL()
            if not _k32.IsProcessInJob(wintypes.HANDLE(handle), wintypes.HANDLE(self.h), ctypes.byref(member)):
                raise OSError(ctypes.get_last_error(), "IsProcessInJob failed")
            return bool(member.value)
        finally:
            _k32.CloseHandle(wintypes.HANDLE(handle))

    def accounting(self) -> dict[str, float]:
        a = _ACCOUNTING()
        _k32.QueryInformationJobObject(self.h, _JOB_ACCT, ctypes.byref(a), ctypes.sizeof(a), None)
        return {
            "cpuSeconds": (a.TotalUserTime + a.TotalKernelTime) / 1e7,
            "totalProcesses": a.TotalProcesses,
            "activeProcesses": a.ActiveProcesses,
        }


# ----------------------------------------------------------------------------- monitoring
class TreeSampler(threading.Thread):
    """Samples CPU% and working set of the whole server process tree every ``interval`` s."""

    def __init__(self, root_pid: int, job: JobObject, interval: float = 0.5) -> None:
        super().__init__(daemon=True)
        self.root = psutil.Process(root_pid)
        self.interval = interval
        self.samples: list[dict[str, Any]] = []
        self._stop_sampling = threading.Event()
        self.job = job
        self.membership: dict[int, bool] = {}
        self._procs: dict[int, psutil.Process] = {}

    def _tree(self) -> list[psutil.Process]:
        try:
            procs = [self.root, *self.root.children(recursive=True)]
        except psutil.Error:
            return []
        out = []
        for p in procs:
            cached = self._procs.get(p.pid)
            if cached is None:
                try:
                    self.membership[p.pid] = self.job.contains(p.pid)
                except OSError:
                    if not p.is_running():
                        continue
                    self.membership[p.pid] = False
                self._procs[p.pid] = p
                try:
                    p.cpu_percent(None)
                except psutil.Error:
                    pass
                cached = p
            out.append(cached)
        return out

    def run(self) -> None:
        self._tree()
        while not self._stop_sampling.wait(self.interval):
            cpu = 0.0
            rss = 0
            pids = []
            for p in self._tree():
                try:
                    cpu += p.cpu_percent(None)
                    rss += p.memory_info().rss
                    pids.append(p.pid)
                except psutil.Error:
                    continue
            self.samples.append({"t": time.time(), "cpuPct": round(cpu, 1), "rssMb": round(rss / 1048576.0, 1), "procs": len(pids), "pids": pids})

    def stop(self) -> None:
        self._stop_sampling.set()

    def window(self, t0: float, t1: float) -> list[dict[str, Any]]:
        return [s for s in self.samples if t0 <= s["t"] <= t1]


def _log(fh: Any, msg: str) -> None:
    line = f"[{datetime.now().isoformat(timespec='milliseconds')}] {msg}"
    print(line, flush=True)
    fh.write(line + "\n")
    fh.flush()


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _diff_signature(diff: dict[str, Any]) -> dict[str, Any]:
    return {
        k: diff.get(k)
        for k in ("type", "category", "risk", "oldPage", "newPage", "oldText", "newText", "needsReview", "source")
        if k in diff
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--old", required=True)
    ap.add_argument("--new", required=True)
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--cpus", type=int, default=4)
    ap.add_argument("--mem-gb", type=float, default=8.0)
    ap.add_argument("--port", type=int, default=18765)
    ap.add_argument("--label", default="run")
    ap.add_argument("--out", default="")
    ap.add_argument("--document-type", default="")
    ap.add_argument("--llm-enabled", default="", help="true/false form field llmEnabled (empty = server default)")
    ap.add_argument("--timeout", type=int, default=900)
    ap.add_argument("--env", action="append", default=[], help="extra KEY=VALUE for the server")
    ap.add_argument("--backend-dir", default="", help="backend tree to serve (default: this repo's backend)")
    args = ap.parse_args()
    if args.runs < 1:
        ap.error("--runs must be positive")

    old_p, new_p = Path(args.old).resolve(), Path(args.new).resolve()
    backend_dir = Path(args.backend_dir).resolve() if args.backend_dir else BACKEND
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out = Path(args.out or (BACKEND.parent / ".data" / "perf_runs" / f"{stamp}-{args.label}")).resolve()
    out.mkdir(parents=True, exist_ok=True)
    log = (out / "harness.log").open("a", encoding="utf-8")

    env = dict(os.environ)
    env.update({
        "DATABASE_URL": f"sqlite+pysqlite:///{(out / 'bench.db').as_posix()}",
        "PDF_COMPARE_DIR": str(out / "pdf-compare"),
        "PERF_EMULATED_CPUS": str(args.cpus),
        "PYTHONPATH": str(SHIM_DIR) + os.pathsep + env.get("PYTHONPATH", ""),
        "PYTHONIOENCODING": "utf-8",
        "PYTHONUTF8": "1",
    })
    for kv in args.env:
        k, _, v = kv.partition("=")
        env[k] = v

    git_rev = subprocess.run(["git", "rev-parse", "HEAD"], cwd=BACKEND, capture_output=True, text=True).stdout.strip()
    git_dirty = subprocess.run(["git", "status", "--porcelain", "backend/app"], cwd=BACKEND.parent, capture_output=True, text=True).stdout
    meta = {
        "label": args.label,
        "startedAt": datetime.now().isoformat(),
        "command": " ".join(sys.argv),
        "backendDir": str(backend_dir),
        "gitHead": git_rev,
        "gitDirtyBackendApp": git_dirty.splitlines(),
        "oldPdf": {"path": str(old_p), "sha256": _sha(old_p), "bytes": old_p.stat().st_size},
        "newPdf": {"path": str(new_p), "sha256": _sha(new_p), "bytes": new_p.stat().st_size},
        "budget": {"cpus": args.cpus, "affinityMask": hex((1 << args.cpus) - 1), "memGb": args.mem_gb},
        "host": {"logicalCpus": psutil.cpu_count(), "memGb": round(psutil.virtual_memory().total / 2**30, 1),
                 "python": sys.version},
        "serverEnvOverrides": {k: env[k] for k in ("DATABASE_URL", "PDF_COMPARE_DIR", "PERF_EMULATED_CPUS")} | dict(kv.partition("=")[::2] for kv in args.env),
    }
    (out / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    _log(log, f"output dir: {out}")

    job = JobObject(args.cpus, int(args.mem_gb * 2**30))
    server_log = (out / "server.log").open("wb")
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(args.port)],
        cwd=backend_dir, env=env, stdout=server_log, stderr=subprocess.STDOUT,
    )
    job.assign(proc.pid)
    _log(log, f"server pid={proc.pid} pinned to {args.cpus} cores, job memory cap {args.mem_gb} GB")
    sampler = TreeSampler(proc.pid, job)
    sampler.start()
    base = f"http://127.0.0.1:{args.port}/api/v1/pdf-compare"
    runs: list[dict[str, Any]] = []
    try:
        with httpx.Client(timeout=120.0, trust_env=False, limits=httpx.Limits(keepalive_expiry=2.0)) as client:
            t_boot = time.time()
            while True:
                try:
                    if client.get(f"{base}/tasks").status_code == 200:
                        break
                except httpx.HTTPError:
                    pass
                if proc.poll() is not None or time.time() - t_boot > 180:
                    raise RuntimeError("server failed to start; see server.log")
                time.sleep(0.5)
            _log(log, f"server ready after {time.time() - t_boot:.1f}s; waiting for warm-worker prewarm to go idle")
            quiet = 0
            t_idle = time.time()
            while quiet < 6 and time.time() - t_idle < 240:
                time.sleep(0.5)
                last = sampler.samples[-1] if sampler.samples else {"cpuPct": 100}
                quiet = quiet + 1 if last["cpuPct"] < 5.0 else 0
            _log(log, f"tree idle (procs={sampler.samples[-1]['procs'] if sampler.samples else '?'})")

            for i in range(1, args.runs + 1):
                acct0 = job.accounting()
                t0 = time.time()
                clock_start = time.perf_counter()
                files = {
                    "old_pdf": (old_p.name, old_p.read_bytes(), "application/pdf"),
                    "new_pdf": (new_p.name, new_p.read_bytes(), "application/pdf"),
                }
                data = {"documentType": args.document_type} if args.document_type else {}
                if args.llm_enabled:
                    data["llmEnabled"] = args.llm_enabled
                _log(log, f"run {i}: POST {base}/tasks?async=true")
                resp = client.post(f"{base}/tasks", params={"async": "true"}, files=files, data=data)
                resp.raise_for_status()
                task_id = resp.json()["data"]["task"]["id"]
                t_post = time.time()
                last_stage = None
                task: dict[str, Any] = {}
                while True:
                    task = client.get(f"{base}/tasks/{task_id}").json()["data"]["task"]
                    stage = (task.get("progress") or {}).get("stage")
                    if stage != last_stage:
                        _log(log, f"run {i}: {task_id} status={task['status']} stage={stage} +{time.time() - t0:.2f}s")
                        last_stage = stage
                    if task["status"] not in {"queued", "running"}:
                        break
                    if time.time() - t0 > args.timeout:
                        raise TimeoutError(f"run {i} exceeded harness timeout")
                    time.sleep(0.2)
                t1 = time.time()
                e2e = time.perf_counter() - clock_start
                acct1 = job.accounting()
                win = sampler.window(t0, t1)
                summary = task.get("summary") or {}
                pages = max(int(summary.get("oldPageCount") or 0), int(summary.get("newPageCount") or 0))
                cpu_s = acct1["cpuSeconds"] - acct0["cpuSeconds"]
                rec = {
                    "run": i,
                    "taskId": task_id,
                    "status": task["status"],
                    "verdict": task.get("verdict"),
                    "error": task.get("error"),
                    "clientStart": datetime.fromtimestamp(t0).isoformat(timespec="milliseconds"),
                    "clientEnd": datetime.fromtimestamp(t1).isoformat(timespec="milliseconds"),
                    "postLatencyS": round(t_post - t0, 3),
                    "endToEndS": e2e,
                    "serverCreatedAt": task.get("createdAt"),
                    "serverFinishedAt": task.get("finishedAt"),
                    "oldPageCount": summary.get("oldPageCount"),
                    "newPageCount": summary.get("newPageCount"),
                    "matchedPages": summary.get("matchedPages"),
                    "avgPerPageS": round(e2e / pages, 4) if pages else None,
                    "diffCount": len(task.get("diffs") or []),
                    "highRiskCount": summary.get("highRiskCount"),
                    "reviewCount": summary.get("reviewCount"),
                    "coverage": summary.get("coverage"),
                    "stageTimingsMs": task.get("stageTimingsMs"),
                    "perfProfile": task.get("perfProfile"),
                    "visualPagesCount": len(task.get("visualPages") or []),
                    "resources": {
                        "jobCpuSeconds": round(cpu_s, 2),
                        "avgCpuUtilPctOfBudget": round(100.0 * cpu_s / (e2e * args.cpus), 1) if e2e else None,
                        "sampledPeakCpuPct": max((s["cpuPct"] for s in win), default=None),
                        "sampledPeakTreeRssMb": max((s["rssMb"] for s in win), default=None),
                        "jobPeakCommitMbSinceStart": job.peak_job_memory_mb(),
                        "maxProcs": max((s["procs"] for s in win), default=None),
                    },
                }
                runs.append(rec)
                (out / f"run{i}_task.json").write_text(json.dumps(task, ensure_ascii=False, indent=1), encoding="utf-8")
                (out / f"run{i}_diff_signatures.json").write_text(
                    json.dumps([_diff_signature(d) for d in task.get("diffs") or []], ensure_ascii=False, indent=1),
                    encoding="utf-8")
                _log(log, f"run {i}: {task['status']} verdict={rec['verdict']} e2e={e2e:.2f}s pages={pages} "
                          f"diffs={rec['diffCount']} cpuUtil={rec['resources']['avgCpuUtilPctOfBudget']}% "
                          f"peakRss={rec['resources']['sampledPeakTreeRssMb']}MB stages={rec['stageTimingsMs']}")
                time.sleep(2.0)
    finally:
        sampler.stop()
        sampler.join()
        try:
            proc.terminate()
            proc.wait(timeout=15)
        except Exception:
            proc.kill()
        server_log.close()
        (out / "resource_samples.json").write_text(json.dumps(sampler.samples), encoding="utf-8")

    e2es = [r["endToEndS"] for r in runs]
    report = {
        **meta,
        "finishedAt": datetime.now().isoformat(),
        "runs": runs,
        "observedJobMembership": sampler.membership,
        "stats": {
            "n": len(e2es),
            "endToEndS": e2es,
            "min": min(e2es) if e2es else None,
            "max": max(e2es) if e2es else None,
            "mean": round(statistics.mean(e2es), 3) if e2es else None,
            "median": round(statistics.median(e2es), 3) if e2es else None,
            "stdev": round(statistics.stdev(e2es), 3) if len(e2es) > 1 else 0.0,
            "allSucceeded": all(r["status"] == "succeeded" for r in runs),
            "allUnder30s": bool(sampler.membership) and all(sampler.membership.values())
            and all(r["status"] == "succeeded" and r["endToEndS"] <= 30 for r in runs),
        },
    }
    (out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    _log(log, f"DONE stats={report['stats']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
