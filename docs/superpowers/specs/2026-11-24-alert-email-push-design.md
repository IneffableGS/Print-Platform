# 告警与邮件推送

日期：2026-11-24

## 目标

在「设置」页配置 SMTP 与多人收件名单，对批量质检中值得值班人员立刻知道的事件发邮件。

## 决策

- 收件人：多人邮箱列表
- SMTP：主机、端口、SSL/TLS、账号、密码在设置页配置；发件人自动使用 SMTP 账号（须为邮箱），不单独配置
- 重要事件由系统固定识别并自动推送，设置页不提供事件开关
- 总开关关闭则一律不发
- 投递失败只记日志/最近结果，不阻断批处理

## 告警事件（系统自动识别）

### P1 紧急
1. `batch_job` / `batch_job_errors`：任务结束且有失败或中断
2. `batch_blocker`：任务中出现 fatal/blocker（严禁上线）合同
3. `batch_scan_failed`：扫描/配对阶段直接失败
4. `batch_interrupted_recover`：进程重启将未完成任务标为中断
5. `schedule_trigger_failed`：定时调度触发但未能开跑（对象存储未配置或执行异常）

### P2 关注
6. `pairing_backlog`：全局 `WAITING_PAIR` 达到 `pairingWaitingThreshold`（默认 10）

### P3 恢复
7. `batch_job_resolved`：同一任务先前开告警后已无失败/中断/致命
8. `schedule_recovered`：定时先前未能启动后再次成功开跑
9. `pairing_backlog_resolved`：待配对积压回落到阈值以下

邮件正文统一含：级别、类别、摘要、关键信息、建议处理、追踪字段（event / job_id / occurred_at）。  
投递结果写入 `alerts.lastResult`（含 level/category/jobId/subject）与 `audit_logs.ALERT_EMAIL`。

## API

- 扩展 `GET/PUT /api/v1/workbench-settings`：增加 `alerts` 对象（含 `pairingWaitingThreshold`）
- `POST /api/v1/workbench-settings/test-email`：发测试邮件

## 非目标

按人差异化事件、企业微信/钉钉、手工单次比对邮件、日报、HTML 富文本模板。
