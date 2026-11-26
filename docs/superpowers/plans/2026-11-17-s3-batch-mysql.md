# 对象存储批量验证 + MySQL Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 支持从 S3 约定目录批量取数并自动验证（含每天 08:00 调度），同时保留浏览器手工上传验证；默认数据库切到 MySQL。

**Architecture:** FastAPI 进程内批处理（S3 客户端 + 任务表 + APScheduler）；批量闭环在服务端复用 `vision` 服务写 `verification_records`；手工路径不变。S3 使用 `incoming/processing/done/failed` 生命周期。

**Tech Stack:** FastAPI、SQLAlchemy 2、PyMySQL、boto3、APScheduler、pytest；前端 React（来源徽章 + 可选批量页）。

**Spec:** `docs/superpowers/specs/2026-11-17-s3-batch-mysql-design.md`

## Global Constraints

- 手工验证零回归；不把 PDF 永久入库。
- 不做 Celery/Kafka；进程内并发默认 `BATCH_CONCURRENCY=2`。
- S3 固定文件名：`underwriting.xml` / `old-platform.pdf` / `new-platform.pdf`。
- 缺 XML 或双侧 PDF 皆无 → item FAILED；合同号目录名必须等于 XML `ContNo`。
- 测试默认 SQLite 内存库；生产/示例默认 MySQL URL。
- 密钥仅环境变量；批量 API 一期无需登录（与 records 一致）。
- 提交信息用英文 concise；仅在用户要求时 commit/push。

## File map

| 文件 | 职责 |
|---|---|
| `backend/app/core/config.py` | MySQL/S3/Batch 配置项 |
| `backend/app/models/records.py` | `source` / `batch_item_id` 列 |
| `backend/app/models/batch.py` | `BatchJobRow` / `BatchJobItemRow` |
| `backend/app/services/s3_layout.py` | 路径解析、policy 校验、前缀拼装 |
| `backend/app/services/s3_client.py` | list/download/copy/delete 抽象 + 假客户端 |
| `backend/app/services/batch_pipeline.py` | 单合同处理：下载→解析→核对→写库→搬迁 |
| `backend/app/services/batch_runner.py` | 建 job、扫 incoming、并发跑 items |
| `backend/app/services/batch_scheduler.py` | APScheduler 注册 |
| `backend/app/api/v1/batch.py` | `/batch/run|jobs|health` |
| `backend/app/api/v1/router.py` | 挂载 batch 路由 |
| `backend/app/main.py` | lifespan 启调度；注册 batch models |
| `backend/pyproject.toml` | pymysql、boto3、apscheduler |
| `deploy/env.example` | 新环境变量 |
| `PRODUCT.md` / `docs/architecture.md` | 产品与架构说明 |
| `src/types/contract.ts` + `VerificationRecordsPanel.tsx` | `source` 徽章 |
| `backend/tests/test_s3_layout.py` 等 | 单测 |

---

### Task 1: Config + MySQL dependency

**Files:**
- Modify: `backend/pyproject.toml`
- Modify: `backend/app/core/config.py`
- Modify: `deploy/env.example`
- Test: `backend/tests/test_config_batch_settings.py`

**Interfaces:**
- Produces: `Settings` fields `s3_*`, `batch_*`; optional dep group `mysql`

- [ ] **Step 1: Write failing test for new settings defaults**

```python
# backend/tests/test_config_batch_settings.py
from app.core.config import Settings

def test_batch_and_s3_settings_defaults():
    s = Settings(database_url="sqlite+pysqlite:///:memory:")
    assert s.s3_prefix == "print-verify/"
    assert s.batch_cron == "0 8 * * *"
    assert s.batch_timezone == "Asia/Shanghai"
    assert s.batch_concurrency == 2
    assert s.batch_schedule_enabled is False  # local-safe default off
```

- [ ] **Step 2: Run test — expect FAIL (fields missing)**

Run: `cd backend && .venv/Scripts/python -m pytest tests/test_config_batch_settings.py -v`

- [ ] **Step 3: Implement settings + deps**

Add to `Settings`:

```python
s3_endpoint_url: str = ""
s3_region: str = "cn-north-1"
s3_access_key_id: str = ""
s3_secret_access_key: str = ""
s3_bucket: str = ""
s3_prefix: str = "print-verify/"
s3_force_path_style: bool = True
batch_schedule_enabled: bool = False
batch_cron: str = "0 8 * * *"
batch_timezone: str = "Asia/Shanghai"
batch_concurrency: int = 2
batch_tmp_dir: str = ""
batch_item_stale_minutes: int = 120
```

In `pyproject.toml` add optional:

```toml
mysql = ["pymysql>=1.1"]
s3 = ["boto3>=1.34"]
batch = ["apscheduler>=3.10"]
```

And include them in `dev` or document install: `pip install -e ".[dev,mysql,s3,batch]"`.

Update `deploy/env.example` with MySQL URL example + S3/Batch keys from spec §8.

- [ ] **Step 4: Run test — expect PASS**

- [ ] **Step 5: Commit** (only if user asked)

```bash
git add backend/pyproject.toml backend/app/core/config.py deploy/env.example backend/tests/test_config_batch_settings.py
git commit -m "feat: add MySQL/S3/batch settings and optional deps"
```

---

### Task 2: Batch models + verification_records source columns

**Files:**
- Create: `backend/app/models/batch.py`
- Modify: `backend/app/models/records.py`
- Modify: `backend/app/main.py` (import batch models)
- Modify: `backend/app/services/records.py` (persist `source`, `batch_item_id`)
- Test: `backend/tests/test_batch_models.py`

**Interfaces:**
- Produces: `BatchJobRow`, `BatchJobItemRow`; `VerificationRecordRow.source`, `.batch_item_id`
- Consumes: existing `Base`

- [ ] **Step 1: Failing test — create tables and insert job/item**

```python
def test_batch_tables_create_and_insert():
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from app.models.records import Base, VerificationRecordRow
    from app.models.batch import BatchJobRow, BatchJobItemRow
    from datetime import datetime, timezone

    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    now = datetime.now(timezone.utc)
    with Session(engine) as s:
        job = BatchJobRow(
            id="job1", created_at=now, updated_at=now,
            trigger="MANUAL", status="PENDING", s3_prefix="print-verify/incoming/",
            total_items=0, success_items=0, failed_items=0, error_summary="",
        )
        s.add(job)
        s.commit()
        assert s.get(BatchJobRow, "job1").trigger == "MANUAL"
```

Also assert `VerificationRecordRow` has `source` default `"MANUAL"`.

- [ ] **Step 2: Run — FAIL until models exist**

- [ ] **Step 3: Implement models**

`batch.py`: map columns exactly as spec §4.2–4.3.  
`records.py`: add:

```python
source: Mapped[str] = mapped_column(String(32), nullable=False, default="MANUAL")
batch_item_id: Mapped[str | None] = mapped_column(String(32), nullable=True, default=None)
```

Update `records.to_api` / create payload to round-trip `source` and `batchItemId`.

Import batch models in `main.py` lifespan `create_all`.

- [ ] **Step 4: Run tests PASS; also `pytest tests/test_records.py -q`**

- [ ] **Step 5: Commit if requested**

---

### Task 3: S3 layout helpers

**Files:**
- Create: `backend/app/services/s3_layout.py`
- Test: `backend/tests/test_s3_layout.py`

**Interfaces:**
- Produces:
  - `parse_policy_dir_key(key: str, prefix: str) -> PolicyDir | None`
  - `build_stage_prefix(prefix, stage, yyyy, mm, dd, policy_no) -> str`
  - `validate_policy_match(dir_policy_no: str, xml_cont_no: str) -> bool`
  - `REQUIRED_XML = "underwriting.xml"`, `OLD_PDF`, `NEW_PDF`

- [ ] **Step 1: Failing tests**

```python
from app.services.s3_layout import (
    parse_policy_dir_key, build_stage_prefix, validate_policy_match,
)

def test_parse_incoming_policy_dir():
    d = parse_policy_dir_key(
        "print-verify/incoming/2026/11/17/2026155082668088/underwriting.xml",
        "print-verify/",
    )
    assert d is not None
    assert d.stage == "incoming"
    assert d.policy_no == "2026155082668088"
    assert d.date_parts == ("2026", "11", "17")

def test_validate_policy_match_strips_spaces():
    assert validate_policy_match("2026155082668088", " 2026155082668088 ")
    assert not validate_policy_match("A", "B")

def test_build_done_prefix():
    assert build_stage_prefix("print-verify/", "done", "2026", "11", "17", "PN1").endswith(
        "done/2026/11/17/PN1/"
    )
```

- [ ] **Step 2: Run FAIL**

- [ ] **Step 3: Implement `s3_layout.py`** with dataclass `PolicyDir(stage, yyyy, mm, dd, policy_no, dir_key)`

- [ ] **Step 4: PASS**

- [ ] **Step 5: Commit if requested**

---

### Task 4: S3 client abstraction + fake

**Files:**
- Create: `backend/app/services/s3_client.py`
- Test: `backend/tests/test_s3_client_fake.py`

**Interfaces:**
- Produces protocol/`S3Storage`:
  - `configured() -> bool`
  - `list_policy_dirs(stage: str, date_prefix: str | None) -> list[PolicyDir]`
  - `list_objects(dir_key: str) -> list[str]`  # filenames under dir
  - `download(key: str, dest: Path) -> None`
  - `upload_bytes(key: str, data: bytes, content_type: str) -> None`
  - `move_dir(src_dir_key: str, dst_dir_key: str) -> None`  # copy+delete all keys
- Produces: `FakeS3Storage` (in-memory dict), `build_s3_storage(settings) -> S3Storage`

- [ ] **Step 1: Failing test with FakeS3Storage**

```python
def test_fake_s3_list_and_move():
    from app.services.s3_client import FakeS3Storage
    fake = FakeS3Storage(prefix="print-verify/")
    fake.put("print-verify/incoming/2026/11/17/PN1/underwriting.xml", b"<xml/>")
    fake.put("print-verify/incoming/2026/11/17/PN1/old-platform.pdf", b"%PDF")
    dirs = fake.list_policy_dirs("incoming", "2026/11/17")
    assert len(dirs) == 1
    fake.move_dir(
        "print-verify/incoming/2026/11/17/PN1/",
        "print-verify/processing/2026/11/17/PN1/",
    )
    assert fake.exists("print-verify/processing/2026/11/17/PN1/underwriting.xml")
    assert not fake.exists("print-verify/incoming/2026/11/17/PN1/underwriting.xml")
```

- [ ] **Step 2: FAIL**

- [ ] **Step 3: Implement Fake + real boto3 wrapper** (`configured` requires bucket + keys)

- [ ] **Step 4: PASS**

- [ ] **Step 5: Commit if requested**

---

### Task 5: Minimal server-side XML ContNo extract + batch item processor (happy path with stubs)

**Files:**
- Create: `backend/app/services/batch_xml.py` — extract ContNo from XML bytes
- Create: `backend/app/services/batch_pipeline.py`
- Test: `backend/tests/test_batch_pipeline.py`

**Interfaces:**
- Produces:
  - `extract_cont_no(xml_bytes: bytes) -> str`
  - `process_policy_item(*, storage, settings, session, job_id, item_id, policy_dir) -> str`  
    returns terminal status `SUCCESS`|`FAILED`
- For P1 最小闭环：若无 PDF 渲染库，**先实现「仅校验 XML + 写一条 PENDING_RETEST/FAIL 记录」的路径**，并留 `run_verification_core(...)` 钩子；下一步 Task 6 接 vision。

- [ ] **Step 1: Tests**

```python
def test_extract_cont_no():
    from app.services.batch_xml import extract_cont_no
    xml = b"<DATASET><LCCont><ContNo>2026155082668088</ContNo></LCCont></DATASET>"
    assert extract_cont_no(xml) == "2026155082668088"

def test_process_fails_without_xml(tmp_path):
    # FakeS3 with only pdf → FAILED + error.json uploaded under failed/
    ...
```

- [ ] **Step 2–4: TDD implement pipeline stages 1–3,7,8** (claim→download→validate→fail/success move). Success without PDFs still FAILED per spec.

- [ ] **Step 5: Commit if requested**

---

### Task 6: Wire verification core (reuse vision + write verification_records)

**Files:**
- Modify: `backend/app/services/batch_pipeline.py`
- Create: `backend/app/services/batch_verify.py` — given local xml/pdf paths, produce record payload
- Test: `backend/tests/test_batch_verify.py` (mock `vision.one_click_verify_page` / `recognize_page`)

**Interfaces:**
- Produces: `build_verification_payload_from_files(xml_path, old_pdf_path|None, new_pdf_path|None) -> dict` compatible with `records.create`
- Mode: `THREE_WAY_REAL` / `OLD_PDF_ONLY` / `NEW_PDF_ONLY`
- `source="BATCH_S3"`, set `batch_item_id`

**Note:** PDF 页渲染若后端尚无，一期策略：
1. Prefer calling existing vision only when page images can be produced; OR
2. Write record with XML-only checks + notes「批量：PDF 文本层待增强」**仅当双 PDF 存在但渲染不可用时**仍应 FAILED 或 PARTIAL — **选：双 PDF 存在则要求至少完成文件存在性 + ContNo 校验，并用 mockable `render_pdf_pages` 接口；默认假实现返回空页列表并标记 verdict `PENDING_RETEST`，真实渲染作为后续增强。**  
   Spec 要求自动验证：实现 `render_pdf_pages` 用 `pypdfium2` 或调用已有工具；若加依赖，写入 `pyproject.toml` optional `pdf = ["pypdfium2"]`。

- [ ] **Step 1: Test with mocked renderer + mocked vision returning fixed audit**

- [ ] **Step 2–4: Implement; on success create verification record via `records` service**

- [ ] **Step 5: Commit if requested**

---

### Task 7: batch_runner + API routes

**Files:**
- Create: `backend/app/services/batch_runner.py`
- Create: `backend/app/api/v1/batch.py`
- Modify: `backend/app/api/v1/router.py`
- Test: `backend/tests/test_batch_api.py`

**Interfaces:**
- `run_batch(session, storage, settings, *, trigger: str, prefix: str | None) -> BatchJobRow`
- API:
  - `POST /api/v1/batch/run` body `{"prefix": optional}`
  - `GET /api/v1/batch/jobs`
  - `GET /api/v1/batch/jobs/{id}`
  - `GET /api/v1/batch/health`

- [ ] **Step 1: API test with FakeS3 injected via app dependency override**

```python
def test_batch_run_processes_one_policy():
    # put xml+old+new in fake incoming
    # POST /api/v1/batch/run
    # assert 200, job status SUCCESS|PARTIAL
    # GET jobs/{id} has 1 item SUCCESS
```

- [ ] **Step 2: FAIL**

- [ ] **Step 3: Implement runner (scan today's incoming or given prefix; concurrency via ThreadPoolExecutor max_workers=settings.batch_concurrency) + routes + deps `get_s3_storage`**

- [ ] **Step 4: PASS; 对象存储未配置时 POST run → 503**

- [ ] **Step 5: Commit if requested**

---

### Task 8: Scheduler + health fields

**Files:**
- Create: `backend/app/services/batch_scheduler.py`
- Modify: `backend/app/main.py` lifespan start/stop scheduler
- Test: `backend/tests/test_batch_scheduler.py` (unit: cron parsed; enabled flag)

**Interfaces:**
- `start_scheduler(app, settings, run_callable)`; store `last_scheduled_at` on app.state
- health returns `{ "s3Configured", "scheduleEnabled", "cron", "lastScheduledAt", "lastJobId" }`

- [ ] **Step 1–4: TDD**; when `batch_schedule_enabled` false, scheduler not started

- [ ] **Step 5: Commit if requested**

---

### Task 9: Docs + frontend source badge (P3 minimal)

**Files:**
- Modify: `PRODUCT.md`, `docs/architecture.md`, spec status already approved
- Modify: `src/types/contract.ts` — `source?: 'MANUAL' | 'BATCH_S3'`
- Modify: `src/components/VerificationRecordsPanel.tsx` — badge 手工/批量对象存储
- Modify: `backend/app/services/records.py` + frontend create payload default `MANUAL`

- [ ] **Step 1: Ensure API returns source; panel shows badge**

- [ ] **Step 2: `npx tsc --noEmit`; `pytest tests/test_records.py tests/test_batch_api.py -q`**

- [ ] **Step 3: Update PRODUCT/architecture with S3 layout + MySQL + batch APIs**

- [ ] **Step 4: Commit if requested**

---

### Task 10: Smoke script / README note for local MySQL + MinIO (optional)

**Files:**
- Modify: `docs/architecture.md` — 启动示例
- Create: `docs/batch-s3-layout.md` — 复制 spec 目录约定给上游同事（短文）

- [ ] **Step 1: Write short ops doc**

- [ ] **Step 2: Done**

---

## Spec coverage check

| Spec section | Task |
|---|---|
| S3 layout + rules | 3, 4, 5 |
| MySQL + batch tables + source columns | 1, 2 |
| Pipeline download→verify→record→move | 5, 6, 7 |
| API run/jobs/health | 7, 8 |
| 08:00 scheduler | 8 |
| Manual path unchanged | 2/6/9 regression tests |
| Frontend source badge | 9 |
| env.example / docs | 1, 9, 10 |

## Placeholder / consistency review

- No TBD. 模拟对象存储 used in tests; real boto3 behind `build_s3_storage`.
- `source` values: `MANUAL` | `BATCH_S3` everywhere.
- Stages: `incoming` / `processing` / `done` / `failed`.
- PDF rendering explicitly mockable in Task 6 to keep TDD unblocked.
