# 1.0.0+5a0f05a5e338 内网验收交接清单

当前状态为 **OFFLINE_READY，内网验收待执行**。本轮整理未连接青云、Oracle、MySQL 或 AI 基座。以下命令在获准的内网验收窗口由对应负责人执行。表中路径和登录路径按工单确认后使用。

## 0. 验收准备

| 项目 | 记录 |
| --- | --- |
| 离线包 | `print-platform-linux-x86_64-offline.tar.gz`，版本 `1.0.0+5a0f05a5e338` |
| 整包 SHA-256 | `075dcf2da1c2d0a7bab49833fb61bf641155af0a62bf609458f965b3f56515e0` |
| 部署基线 | Linux x86_64、Python 3.11.18、99 个 wheels、服务端口 8011、初始审核员 linbowen |
| 执行顺序 | 包校验 → 青云 / Oracle / MySQL 探针 → AI 场景 → 真实保单 → 跑批与交接签字 |
| 取证责任 | 执行人记录时间、工单、版本、环境、退出码和证据文件位置，复核人签字确认结果 |
| 停止条件 | 包校验失败、目标环境与工单不符、凭据或源文件意外外泄、任意必做项失败或取证不足时暂停推进 |

用部署手册完成安装。使用 Bash，准备 `curl` 和已有的离线 Python。证据目录由验收组预先创建并授权写入，样本目录由资料负责人授权只读。以下示例以当前运行实例的 `/civs/.env` 和本机回环 API 为准。

```bash
# 在离线包和校验文件所在目录执行
sha256sum -c print-platform-linux-x86_64-offline.tar.gz.sha256

cd /civs
sha256sum --check --strict --quiet SHA256SUMS
cat RELEASE.json
set -o pipefail
umask 077
EVIDENCE=$(mktemp -d /secure/acceptance/civs-XXXXXXXX)
PY=/civs/backend/.venv/bin/python
CIVS_ENV_FILE=/civs/.env
API=http://127.0.0.1:8011
read -rp '授权扫描日期（YYYY-MM-DD）: ' SCAN_DATE
read -rp '授权青云扫描前缀: ' ACCEPT_SCAN_PREFIX
read -rp '单条授权保单编号文件的绝对路径: ' POLICY_FILE
test -r "$POLICY_FILE"

diag() { "$PY" /civs/scripts/doctor.py diagnose --env-file "$CIVS_ENV_FILE" "$@"; }
diag --check local 2>&1 | tee "$EVIDENCE/00-local.log"
diag --check service --api-url "$API" 2>&1 | tee "$EVIDENCE/00-service.log"
```

已安装环境的包清单校验应在验收目录确认，升级现场按《离线部署手册》保留旧版本与配置备份。核对实际 MySQL 库、青云前缀、Oracle 服务和 AI 场景版本，只记录脱敏配置摘要。证据留在受控目录，交接单仅引用证据位置及摘要。保单号、PDF、EDOR_URL、令牌和完整响应按所在环境的数据权限管理。所有 `tee` 命令同时记录退出码；必做项出现 `SKIP` 视为证据不足。

## 1. 青云对象存储

```bash
diag --check qingcloud --date "$SCAN_DATE" --s3-prefix "$ACCEPT_SCAN_PREFIX" \
  --download-sample 2>&1 | tee "$EVIDENCE/01-qingcloud.log"
```

- **通过标准**：对应的 DNS、TCP、HTTPS TLS 检查通过，签名列举 `qingcloud.signed-list`、按日发现 `qingcloud.discovery` 与 PDF 下载校验 `qingcloud.pdf` 均为 `PASS`。核对发现数、无效命名数和重复数与事先确定的样本清单一致。对无年份路径，用含当年和上年对象的授权测试前缀验证只纳入工单指定日期的对象；月/小时布局按业务时区核对 `LastModified`。需验证写出时，在独立验收结果前缀执行第 6 节，确认只写该前缀下的结果，源对象保持原位。
- **取证**：保存脱敏 doctor 日志、扫描日期与时区、各计数、样本页数和文件 SHA-256。对象存储管理员保留测试样本元数据及源对象前后版本或 ETag 对照。
- **回滚条件与操作**：签名、证书、权限、跨日/跨年筛选、重复选择、文件完整性或源对象保护任一失败，停止相应跑批，在验收配置中设 `S3_UPLOAD_RESULT_JSON=false` 并重启对应实例，恢复验收前的对象存储配置。保留失败任务与对象元数据，由存储管理员修正后复验。源对象恢复由存储管理员按版本记录操作。

## 2. Oracle 配对与目标 PDF

```bash
diag --check oracle --policy-file "$POLICY_FILE" \
  2>&1 | tee "$EVIDENCE/02-oracle.log"
```

- **通过标准**：`oracle.login`、`oracle.table`、`oracle.policy`、`oracle.url` 均通过。会话执行只读查询，配置的表和字段可访问，绑定查询得到预期匹配行数和唯一有效 EDOR_URL。目标资源返回 HTTP 200 或 206，并在第 5 节通过完整下载及 PDF 校验。在验收数据检查无记录、空 URL、重复冲突，确认无法配对的记录保持等待或失败状态。
- **取证**：保存脱敏日志、Oracle 服务及表的内部标识、匹配行数、目标 HTTP 状态和批次事件。签名 URL 只记录到期窗口与脱敏状态。
- **回滚条件与操作**：连通、认证、表权限、绑定查询、目标 URL 或双侧保单关联异常时，暂停跑批，恢复上一套已验证的数据源设置。失败明细保留供续跑。由 Oracle 负责人恢复正确的数据映射后再尝试配对。

## 3. MySQL 主库与可选回传数据源

常规验收只执行只读探针。升级工单单独批准后，由 DBA 使用预先配置的 `mysql_config_editor` 登录路径运行备份和 DDL。先在独立恢复实例验证备份可恢复，完成存量记录抽检后，再进入正式变更窗口。

```bash
diag --check mysql 2>&1 | tee "$EVIDENCE/03-mysql.log"
# 以下三条由 DBA 按批准的存量库升级工单执行
mysqldump --login-path=ppf-acceptance --single-transaction --routines --triggers --events ppf \
  > "$EVIDENCE/ppf-before.sql"
sha256sum "$EVIDENCE/ppf-before.sql" > "$EVIDENCE/ppf-before.sha256"
mysql --login-path=ppf-acceptance ppf < /civs/docs/mysql-migration-v2.sql \
  > "$EVIDENCE/03-migration.log" 2>&1
mysql --login-path=ppf-acceptance --batch --skip-column-names ppf \
  -e "SELECT meta_value FROM pp_schema_meta WHERE meta_key='schema_release'" \
  > "$EVIDENCE/03-schema-release.txt"
diag --check mysql 2>&1 | tee "$EVIDENCE/03-mysql-after.log"
```

- **通过标准**：`mysql.login` 与 `mysql.schema` 均为 `PASS`，增量升级正常退出，预期架构发布号为 `2026.12.09.h1`。在独立验收库重复升级并比对任务、条目、差异、台账和审计记录的数量、关键行及唯一索引。第 6 节同一幂等键返回同一任务，失败续跑保留成功项，任务明细与数据库状态一致。
- **可选 MySQL 回传源**：实际采用 `qingcloud_mysql` 时，完成第 6 节登录后运行 `api -X POST "$API/api/v1/batch/connections/check"`，确认 `data.pipelineMode=QINGCLOUD_MYSQL`、`data.pubEmail.ok=true`、`data.ready=true`，再用一条授权保单跑批验证 `BUSINESS_NO → EDOR_URL`。`doctor --check mysql` 检查主库，回传数据源由此单独验收。
- **取证**：保存主库探针、DDL 日志、受控备份摘要、独立恢复演练结果、迁移前后脱敏行数与样本校验、任务和审计标识。备份文件仅由 DBA 保管。
- **回滚条件与操作**：主库不可用、架构不兼容、记录或索引异常、幂等失效时停止新写入和定时任务。检查旧应用与现有架构兼容性。需恢复数据库时，由 DBA 按变更工单用已验真的升级前全量备份恢复并复核，不做删列式逆向 DDL。脚本 `docs/mysql-migration-v2-rollback.sql` 仅提供操作指引。恢复后重新执行探针和一次受控跑批。

## 4. AI 基座文本场景

```bash
diag --check ai 2>&1 | tee "$EVIDENCE/04-ai.log"
# 仅在验收基座使用场景负责人确认的未发布版本，预期非零退出
read -rp '验收基座的未发布版本号: ' UNPUBLISHED_VERSION
MODEL_VERSION_AUDIT="$UNPUBLISHED_VERSION" "$PY" /civs/scripts/doctor.py diagnose \
  --check ai --env-file "$CIVS_ENV_FILE" 2>&1 | tee "$EVIDENCE/04-ai-negative.log"
```

- **通过标准**：`ai.scene` 对应批准的文本 `audit` 版本，`ai.auth`、`ai.input-budget`、`ai.contract` 执行成功。基座确认请求仅含矩阵文本和关联值，响应返回同一 `matrixRef` 和完整字段状态。负例必须失败且没有可采纳的建议。由基座负责人在验收场景验证 Token 到期及 401 刷新、429 冷却、服务中断熔断、配额与实际 tokenizer 上限。以第 5 节启用 AI 重跑已知差异，比较规则结论、覆盖和证据与关闭 AI 的对照结果。
- **取证**：保存脱敏 doctor 报告、场景版本、基座请求 ID、实际 HTTP 状态、尝试和重试计数、平台确认的输入与配额上限、AI 意见及确定性裁决的脱敏摘要。记录部署副本数及对应配额。
- **回滚条件与操作**：发现图片或敏感原值外发、关联错配仍被采纳、AI 改写确定性裁决，立即关闭验收实例的 AI 辅助并隔离异常版本。鉴权、额度或场景发布失败时关闭 AI 辅助，恢复已验证场景配置，先用确定性路径复验。登录后可使用第 5 节的 `api` 函数执行 `api -X PUT -H 'Content-Type: application/json' -d '{"llmAssist":{"enabled":false}}' "$API/api/v1/workbench-settings"`。恢复 AI 后重跑契约探针和带差异样本。

## 5. 真实保单回归

### 5.1 来源与下载

```bash
# Oracle 路线。MySQL 回传路线使用第 6 节的连接测试和单保单跑批。
diag --check policy --date "$SCAN_DATE" --s3-prefix "$ACCEPT_SCAN_PREFIX" \
  --policy-file "$POLICY_FILE" 2>&1 | tee "$EVIDENCE/05-policy-source.log"

# 使用已经由资料负责人放入受控目录的基准、目标和预期差异清单
read -rp '基准 PDF 完整路径: ' BASE_PDF
read -rp '目标 PDF 完整路径: ' TARGET_PDF
sha256sum "$BASE_PDF" "$TARGET_PDF" > "$EVIDENCE/05-inputs.sha256"
# 目标 x86_64 主机具备 AVX 时，单独验证 PaddleOCR 原生推理
OCR_ENGINE_PREFERENCE=paddleocr "$PY" /civs/scripts/ocr_smoke_test.py --root /civs \
  2>&1 | tee "$EVIDENCE/05-paddleocr.log"
```

`policy.compare` 仅说明本地引擎完成检查。按批准的预期差异清单解读实际裁决，尤其要区分已知差异与覆盖不足。

### 5.2 手动双版比对与持久化终验

API 示例使用验收实例的已授权账户。令牌请求头存放在独立临时文件，退出时清理。机器重启或会话异常中止后由执行人确认临时权限文件已清理。

```bash
AUTH_FILE=$(mktemp "$EVIDENCE/.auth-header.XXXXXXXX")
trap 'rm -f -- "$AUTH_FILE"' EXIT
read -rp '已授权的验收账号: ' LOGIN_USER
read -rsp '验收账号密码: ' LOGIN_PASSWORD
printf '\n'
printf '%s\0%s' "$LOGIN_USER" "$LOGIN_PASSWORD" |
  "$PY" -c 'import json,sys; u,p=sys.stdin.buffer.read().decode("utf-8").split(chr(0),1); print(json.dumps({"username":u,"password":p}))' |
  curl --noproxy '*' --fail-with-body -sS -H 'Content-Type: application/json' \
    --data-binary @- "$API/api/v1/auth/login" |
  "$PY" -c 'import json,sys; print("Authorization: Bearer "+json.load(sys.stdin)["data"]["token"])' > "$AUTH_FILE"
unset LOGIN_PASSWORD
test -s "$AUTH_FILE"
# 仅在部署启用了独立管理令牌时，由运行责任人追加到临时头文件。
# read -rsp '验收管理令牌: ' ADMIN_TOKEN; printf '\n'
# printf 'X-Admin-Token: %s\n' "$ADMIN_TOKEN" >> "$AUTH_FILE"; unset ADMIN_TOKEN
api() { curl --noproxy '*' --fail-with-body -sS -H "@$AUTH_FILE" "$@"; }
field() {
  "$PY" -c '
import json
import sys
value = json.load(sys.stdin)
for key in sys.argv[1:]:
    value = value[key]
print(value)
' "$@"
}

api -F "old_pdf=@$BASE_PDF" -F "new_pdf=@$TARGET_PDF" \
  -F documentType=policy_contract -F llmEnabled=false \
  "$API/api/v1/pdf-compare/tasks?async=true" > "$EVIDENCE/05-submit.json"
TASK=$(field data task id < "$EVIDENCE/05-submit.json")
for attempt in $(seq 1 300); do
  api "$API/api/v1/pdf-compare/tasks/$TASK" > "$EVIDENCE/05-result.json" || break
  status=$(field data task status < "$EVIDENCE/05-result.json") || break
  case "$status" in succeeded|failed|cancelled) break ;; esac
  sleep 2
done
test "${status:-}" = succeeded
printf '{"compareTaskId":"%s"}' "$TASK" |
  api -H 'Content-Type: application/json' --data-binary @- \
    "$API/api/v1/pdf/final-verifications" > "$EVIDENCE/05-final.json"
api "$API/api/v1/pdf-compare/tasks/$TASK/report" > "$EVIDENCE/05-report.json"
sha256sum -c "$EVIDENCE/05-inputs.sha256"
```

- **通过标准**：单边页数、配对页、未检区域、核心字段、差异位置和不可变原始证据均与人工标注及当前生产对照一致。金额、等待期、日期、否定、表格、印章、二维码和签章的已知差异均能追溯到原始位置。使用授权的相同样本、确有变化样本和覆盖中断样本，分别核查一致、差异及 Fail-Closed。比对完成前可用搜索和分类，完成后可见差异和定位，JSON 与 AI 面板默认折叠并可独立展开。在允许外发脱敏矩阵的样本上把 `llmEnabled` 改为 `true`，另存证据并核对确定性结果等价。
- **取证**：保存输入哈希、页数、复核清单、实际 OCR 引擎、完整任务和终验结果、覆盖与差异截图。性能验收使用相同输入、硬件预算、OCR 配置和 API 入口，对照版本同步测量。以提交至收到终态全量响应为时间边界；如验收项包含 4 核、8 GiB、30 秒目标，每版本至少三次连续完整运行并逐次达标，保留原始耗时与资源曲线。保持冻结基线和源 PDF 只读。
- **回滚条件与操作**：出现错配保单、实质差异漏检、覆盖下降后误判一致、核心字段错误，或适用的性能验收未达标时停止发布，保留原始证据，按总体回滚恢复上一已验收版本并用同哈希输入复验。

## 6. 手动跑批、定时触发与失败续跑

在独立验收前缀或验收实例执行。开始前记录工作台原有定时设置，约定一个可安全恢复的目标下载故障以及一条健康样本，用于续跑与隔离验证。

```bash
api -X POST "$API/api/v1/batch/connections/check" > "$EVIDENCE/06-connections.json"
api "$API/api/v1/workbench-settings" > "$EVIDENCE/06-settings-before.json"
read -rp '允许跑批的测试前缀: ' BATCH_PREFIX
read -rp '允许跑批的单条保单编号文件: ' BATCH_POLICY_FILE
KEY="acceptance-$(date -u +%Y%m%d%H%M%S)-$$"
"$PY" -c 'import json,pathlib,sys; print(json.dumps({"prefix":sys.argv[1],"policyNos":[pathlib.Path(sys.argv[2]).read_text(encoding="utf-8-sig").strip()],"async":True}))' \
  "$BATCH_PREFIX" "$BATCH_POLICY_FILE" > "$EVIDENCE/06-trigger-body.json"
for attempt in 1 2; do
  api -H 'Content-Type: application/json' -H "Idempotency-Key: $KEY" \
    --data-binary "@$EVIDENCE/06-trigger-body.json" "$API/api/v1/batch/jobs" \
    > "$EVIDENCE/06-trigger-$attempt.json"
done
JOB=$(field data job id < "$EVIDENCE/06-trigger-1.json")
test "$JOB" = "$(field data job id < "$EVIDENCE/06-trigger-2.json")"
api "$API/api/v1/batch/jobs/$JOB" > "$EVIDENCE/06-job.json"
api "$API/api/v1/batch/jobs/$JOB/events" > "$EVIDENCE/06-events.json"

# 故障批次已达终态并恢复验收下载端点后执行；如果故障批次是另一任务，先把 JOB 赋为该任务 ID。
api -H 'Content-Type: application/json' -d '{"async":true}' \
  "$API/api/v1/batch/jobs/$JOB/runs" > "$EVIDENCE/06-resume.json"
api "$API/api/v1/batch/jobs/$JOB/items" > "$EVIDENCE/06-items-after-resume.json"
api "$API/api/v1/batch/jobs/$JOB/events" > "$EVIDENCE/06-events-after-resume.json"

# 只在独立验收实例设置测试前缀并启用定时。
read -rp '批准的首个触发时点（业务时区 HH:MM）: ' SCHEDULE_TIME
"$PY" -c 'import json,sys; print(json.dumps({"scanPrefix":sys.argv[1],"scheduleEnabled":True,"scheduleTime":sys.argv[2],"scheduleIntervalMinutes":60}))' \
  "$BATCH_PREFIX" "$SCHEDULE_TIME" > "$EVIDENCE/06-schedule-test.json"
api -X PUT -H 'Content-Type: application/json' --data-binary "@$EVIDENCE/06-schedule-test.json" \
  "$API/api/v1/workbench-settings" > "$EVIDENCE/06-settings-test.json"
# 等待批准的触发时点，再查状态
api "$API/api/v1/health" > "$EVIDENCE/06-scheduler.json"
api "$API/api/v1/batch/jobs" > "$EVIDENCE/06-scheduled-jobs.json"
# 结束后恢复原有定时与扫描设置
"$PY" -c 'import json,sys; s=json.load(sys.stdin)["data"]["settings"]; print(json.dumps({k:s[k] for k in ("scanPrefix","scheduleEnabled","scheduleTime","scheduleIntervalMinutes")}))' \
  < "$EVIDENCE/06-settings-before.json" |
  api -X PUT -H 'Content-Type: application/json' --data-binary @- \
    "$API/api/v1/workbench-settings" > "$EVIDENCE/06-settings-restored.json"
```

- **通过标准**：同一 `Idempotency-Key` 对应同一批次。带故障的验收批次在健康条目完成后进入可诊断的终态，修复后只推进未成功条目，已有成功证据不重复写入。多条目隔离用例另备同一前缀下的故障样本与健康样本。定时器显示运行及真实 `nextScheduledAt`，按业务时区触发且登记 `SCHEDULE` 批次。批量任务页面的结果、事件和差异与 API 一致。关闭测试定时任务后恢复原设置。
- **取证**：保存连接报告、幂等键、批次与条目标识、调度时间、前后状态、事件、源对象保护记录及工作台截图。续跑和定时批次须在终态重取结果与事件，避免用初始快照签字。
- **回滚条件与操作**：重复入库、成功项被重跑覆盖、调度重复或漏触发、证据与数据库不一致时关闭验收定时与写出，保留任务和审计记录。运行中的验收任务可通过 `POST /api/v1/batch/jobs/{id}/cancellations` 停止。复核原有运行任务后恢复上一套设置。

## 7. 签字与总体回滚

交接单逐项记录执行人、复核人、窗口时间、版本、结果、证据地址和遗留事项。必做项全部通过后，才记录内网验收通过。未经实际执行的真实服务探针、原生 PaddleOCR 与真实样本回归继续标为待验证。

需要总体回滚时，停止新任务并保全本次证据与待处理任务，按工单重启上一已验收版本及配置。涉及架构或业务数据时按第 3 节由 DBA 执行批准的恢复。恢复后重跑服务健康、受影响的依赖探针、同哈希保单对以及一条受控跑批，再恢复定时调度。

```bash
# systemd 部署的服务切换步骤。恢复已验收的应用与配置后再启动。
sudo systemctl stop civs
# 按部署手册和变更工单恢复上一版本，DBA 完成适用的数据库回滚
sudo systemctl start civs
diag --check service --api-url "$API" 2>&1 | tee "$EVIDENCE/07-rollback-service.log"
```

- [离线部署手册](DEPLOY_OFFLINE_LINUX.md)
- [Matrix-Only 审计](ai-matrix-audit.md)
- [AI 基座文本场景](ai-base-scene-prompts.md)
