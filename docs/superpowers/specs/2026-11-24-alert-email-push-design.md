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

1. `batch_job_errors`：任务结束且有失败或中断
2. `batch_blocker`：任务中出现 fatal/blocker（严禁上线）合同
3. `schedule_trigger_failed`：定时调度触发但未能开跑（如 S3 未配置）

## API

- 扩展 `GET/PUT /api/v1/workbench-settings`：增加 `alerts` 对象
- `POST /api/v1/workbench-settings/test-email`：发测试邮件

## 非目标

按人差异化事件、企业微信/钉钉、手工单次比对邮件、日报。
