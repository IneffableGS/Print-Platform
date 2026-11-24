# 批量任务审计体系 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 每一次真正启动的批量任务都先落库，每一份扫到的合同都有明细，每一条差异都能从任务追到合同再追到字段，中断和部分失败也不会把记录冲掉。

**Architecture:** 沿用现有 `batch_jobs` / `batch_job_items` / `verification_records`，补任务事件表和差异明细表。任务行在扫描之前提交；合同明细在处理前提交；每份合同用独立会话提交结果。差异复用已有核对结果，不另写一套 PDF 引擎。前端批量页只读这些表。

**Tech Stack:** FastAPI、SQLAlchemy、SQLite/MySQL、React。现有表通过 `schema_migrate.py` 加列，`create_all` 建新表。

**Spec:** 用户 2026-11-20 提出的《批量任务管理与全链路执行记录体系重构》。产品事实仍以 `PRODUCT.md` 为准，界面沿用 `DESIGN.md` 的 `.wb-row` / `.wb-badge` / `.wb-title`。

## Global Constraints

- 新合同默认仍从青云对象存储读取；旧合同仍在服务器目录。`local_new_pdf_dir` 默认空，生产不指向 `D:\RUI`。
- 批量仍不把 XML 当对比输入。
- 不删除已有 `verification_records`、用户和文件。
- 未真正进入 `run_batch` 的请求（例如青云未配置时接口直接 503）不制造任务行。
- 一旦进入 `run_batch`，必须先提交任务行，再扫描、再处理。
- 配不齐的合同记为 `SKIPPED`，不能从任务里消失。
- 服务重启后，仍处于 `RUNNING` 且无法证明已完成的任务标为 `INTERRUPTED`，不得标成成功。
- 差异明细从已有核对结果写入，不新建第三套解析器。
- 前端不使用内存假数据充当历史。

---

## 1. 当前实现与缺陷

链路是：`BatchJobsPanel` → `POST /api/v1/batch/run` → `run_batch` → `pair_new_pdfs_with_local_old` → `process_policy_bundle` → `verification_records`。列表读 `GET /api/v1/batch/jobs`，数据源是进程配置的 `database_url`（默认 `.data/print_platform.db`）。

已有两张表，没有外键：

- `batch_jobs`：id、时间、trigger、status、s3_prefix、total/success/failed、error_summary。
- `batch_job_items`：job_id、policy_no、status、文件键、mode、verification_record_id、error_message。

状态只有 `RUNNING` / `SUCCESS` / `PARTIAL` / `FAILED`，明细只有 `PENDING` / `RUNNING` / `SUCCESS` / `FAILED`。没有事件表，没有差异表。`batch_item_stale_minutes` 只写在配置里，没有任何代码读取它。

`run_batch` 在扫描之前会 `flush` 任务行，并在建完明细后 `commit` 一次（`backend/app/services/batch_runner.py` 约 64–113 行）。HTTP 和定时任务传入 `session_factory`，每份合同在独立会话里 `commit`。所以：**不是“只有全部成功才写记录”**，失败和部分成功也会写；也不是前端把记录滤掉了。`GET /jobs` 原样返回库里的行，上限 100，没有筛选。

缺陷：

- 配不齐的合同被 `pair_new_pdfs_with_local_old` 直接 `continue`，永远没有明细。`docs/mysql-schema.sql` 也写了「新旧合同都齐才建行」。
- 青云未配置时，`run_batch` 在插入之前抛错，定时任务直接 return。这是「未启动」，不是丢记录。
- 同一请求会话、不传 `session_factory` 时，明细状态要等到函数末尾那次 `commit` 才持久。中途杀掉进程，库里只留着第一次提交时的 `RUNNING` 任务和 `PENDING` 明细。
- 进程重启不会把残留的 `RUNNING` 收成 `INTERRUPTED`。
- 没有取消，没有幂等键。重复点击会建多条任务。
- 批量核对目前只写一条保单号检查进 `verification_records.checks_snapshot`（`batch_verify.py`）。字段差异没有独立行。
- 列表没有分页、搜索、进度、耗时、发起人；详情是弹窗，不能进到合同差异。

## 2. 这次页面为空的根因

两层，不要混在一起。

**这次验证没有进工作台库。** 验证脚本把任务写进 `.data/batch-local-test/batch.db`。正在跑的服务读 `.data/print_platform.db`。后者 `batch_jobs = 0`，`GET /api/v1/batch/jobs` 返回 `{"data":{"jobs":[]}}`。侧库里有 `BJ-8885122b`，两条明细都是 `SUCCESS`。前端按真实接口渲染，所以显示「暂无批量任务」。这不是查询 bug。

**产品规则会让扫到的合同没有明细。** 即使写入工作台库，`1237202611112031638`（只有新合同）和 `1237202611112027802`（只有旧合同）也不会出现。代码位置：`backend/app/services/s3_layout.py` 的 `pair_new_pdfs_with_local_old`，缺一侧就 `continue`。对应调用点是 `batch_runner.py` 里只给 `bundles` 建 `BatchJobItemRow`。

## 3. 目标数据模型与状态机

保留并扩展现有两张表，新增两张表。已有验证记录表不动，用 `verification_record_id` 关联。

### batch_jobs 增补

- `name` 任务名称，默认识别来源加时间。
- `job_type`：`CONTRACT_COMPARE`。
- `actor`：手动为当前用户，定时为 `scheduler`。
- `source`：`QINGCLOUD` 或 `LOCAL_NEW`。
- `pending_items`、`running_items`、`skipped_items`、`interrupted_items`。
- `diff_count`、`issue_count`。
- `progress` 0–100，由终态明细 / 总明细计算。
- `duration_ms`。
- `rules_version`：固定字符串，例如 `batch-audit-1`。
- `config_json`：扫描日、前缀、旧合同目录、是否本地新合同。不写密钥。
- `idempotency_key`，可空，唯一索引。

状态：`PENDING` → `RUNNING` → `COMPLETED` | `COMPLETED_WITH_ERRORS` | `FAILED` | `INTERRUPTED`。取消为 `CANCELLING` → `CANCELLED`。已落库的旧值在读取时映射：`SUCCESS`→`COMPLETED`，`PARTIAL`→`COMPLETED_WITH_ERRORS`。新写入不再使用旧名字。

### batch_job_items 增补

- `started_at`、`duration_ms`。
- `old_pdf_name`、`new_pdf_name`、`old_sha256`、`new_sha256`。
- `diff_count`、`issue_count`、`severity`（`none` / `minor` / `major` / `blocker`）。
- `skip_reason`：`MISSING_NEW`、`MISSING_OLD`、`UNREADABLE_NAME`。
- `outcome`：对比结论，来自验证记录的 verdict，不替代 status。

明细状态：`PENDING`、`RUNNING`、`SUCCESS`、`FAILED`、`SKIPPED`、`INTERRUPTED`。`SKIPPED` 在任务创建扫描后立刻提交，不进入执行器。

### batch_job_events

`id`、`job_id`、`item_id` 可空、`at`、`level`（`info` / `warning` / `error`）、`stage`（`create` / `scan` / `item` / `finish` / `recover`）、`message`、`detail` 文本。堆栈放 `detail`，列表只给摘要。

### batch_job_findings

`id`、`job_id`、`item_id`、`verification_record_id` 可空、`field_key`、`field_label`、`section`、`old_value`、`new_value`、`xml_value`、`diff_type`（`modified` / `missing` / `format` / `match`）、`severity`、`needs_review`、`basis`、`status`（`open`）。一条 finding 对应核对结果里的一个字段，不把整份 PDF 文本塞进主表。

外键：items.job_id → jobs.id，events.job_id → jobs.id，findings.item_id → items.id。SQLite 需在连接上打开外键；MySQL 用 InnoDB。

## 4. 数据流

1. `POST /batch/run` 若带 `Idempotency-Key` 且已有同键任务，直接返回该任务，不新建。
2. 插入 `PENDING` 任务和 `create` 事件，立刻 `commit`。
3. 改为 `RUNNING` 并 `commit`，然后扫描。
4. 每一份新合同、旧合同都建明细。两侧都在的为 `PENDING`；缺一侧的为 `SKIPPED` 并写原因。同一次 `commit`。
5. 只把 `PENDING` 明细交给现有 `process_policy_bundle`。开始时改 `RUNNING` 并提交；结束时在该合同自己的会话里写状态、验证记录、findings、事件，再 `commit`。一份失败不影响其他份。
6. 全部明细离开 `PENDING`/`RUNNING` 后汇总。有失败或异常为 `COMPLETED_WITH_ERRORS`；全部成功或只有跳过且没有失败为 `COMPLETED`；扫描或汇总自身失败为 `FAILED`。`error_summary` 保留首条错误。
7. 进程启动时，把 `RUNNING` 任务和仍为 `RUNNING` 的明细改为 `INTERRUPTED`，写 `recover` 事件。不自动重跑。
8. 取消只把尚未开始的 `PENDING` 改为 `SKIPPED`（原因 `CANCELLED`），正在跑的那份跑完后任务变为 `CANCELLED`。第一阶段可以先做「不再领取新明细」。

青云未配置仍返回 503，不建任务。扫描结果为零份文件时，任务仍在，状态 `COMPLETED`，总数 0，事件写明「本次扫描没有合同」。

## 5. API

- `GET /api/v1/batch/jobs?status&q&limit&offset` 分页列表，含进度、耗时、差异数、问题数、发起人。
- `GET /api/v1/batch/jobs/{id}` 概览加计数。
- `GET /api/v1/batch/jobs/{id}/items?status&q&limit&offset` 合同明细。
- `GET /api/v1/batch/jobs/{id}/findings?severity&itemId` 差异。
- `GET /api/v1/batch/jobs/{id}/events` 事件。
- `GET /api/v1/batch/items/{itemId}` 单份合同，带 findings 和 `verificationRecordId`。
- `POST /api/v1/batch/jobs/{id}/cancel`。
- `POST /api/v1/batch/run` 行为改为上述生命周期，响应仍是任务对象。

合同详情页复用现有验证记录阅读，不复制 PDF 双屏组件。`verificationRecordId` 跳到已有记录。

## 6. 前端

批量任务页继续用 `.wb-row`、`.wb-badge`、`.wb-title`、`.wb-meta`。列表增加状态、进度、成功/失败/跳过、差异数、耗时、发起人。筛选用现有输入和 chip，不做新视觉组件。选中任务后在同一页展开四个区域：概览、合同明细、问题汇总、事件。点合同打开已有验证记录，不新做一套对照器。

空列表文案改为：还没有启动过批量任务。青云未配置时按钮保持禁用，并说明这次点击不会产生任务。

`DESIGN.md` 只更新「批量任务」那一条：由「列表 + 详情弹窗」改为「列表 + 页内详情」，组件仍是现有行和徽章。

## 7. 分阶段与验收

### 任务 1：状态机与启动即落库

- [ ] 写失败测试：进入 `run_batch` 后、扫描抛错前，库里已有 `PENDING` 或 `RUNNING` 任务。
- [ ] 写失败测试：只有新合同或只有旧合同的文件会变成 `SKIPPED` 明细，任务仍完成。
- [ ] 写失败测试：一份合同处理抛错，另一份成功，任务为 `COMPLETED_WITH_ERRORS`，成功明细还在。
- [ ] 写失败测试：启动时把残留 `RUNNING` 标为 `INTERRUPTED`，不标成功。
- [ ] 实现模型、迁移、`run_batch` 提交点和恢复函数，使上述测试通过。
- [ ] 跑 `backend` 里现有 batch 测试，更新仍断言旧状态名的用例。

### 任务 2：事件与差异明细

- [ ] 写失败测试：创建、扫描、单份成功、单份失败各有一条事件。
- [ ] 写失败测试：核对结果里的非 MATCH 字段会变成 `batch_job_findings` 行，并带旧值、新值、严重程度。
- [ ] 在 `process_policy_bundle` 成功和失败路径写入事件和 findings。比对仍调用现有 `build_verification_payload_from_files`，把 `checksSnapshot` 拆成 findings。
- [ ] 跑 batch 与 records 测试。

### 任务 3：查询 API

- [ ] 写失败测试：列表分页、按状态筛选、详情、明细、findings、events 与库一致。
- [ ] 写失败测试：同一个 `Idempotency-Key` 第二次返回原任务，不增加行数。
- [ ] 实现路由。不改青云未配置时的 503。

### 任务 4：前端批量页

- [ ] 列表与详情改为读新接口。进行中的任务每 3 秒刷新一次，终态停止。
- [ ] 合同行能打开对应验证记录。
- [ ] 按 `DESIGN.md` 改文案和页内详情，并改 `DESIGN.md` 的批量任务条目。
- [ ] 在浏览器里打开批量任务页：空库显示空状态；写入一条真实任务后能看到状态、明细和事件。

### 验收

- 工作台库里能看到每一次进入 `run_batch` 的任务，包括随后失败的。
- 配不齐的合同以 `SKIPPED` 出现，并写明缺的是哪一侧。
- 部分失败不会回滚已成功的合同。
- 重启后的半成品是 `INTERRUPTED`。
- 刷新页面后记录仍在，数据来自 API。
- 自动化测试覆盖：启动即提交、跳过、部分失败、中断恢复、幂等键。
