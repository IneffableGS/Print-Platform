# 对象存储批量验证目录约定

给上游投递与运维对齐用。

## 布局与只读原则

**核心约束：本系统对 Linux 服务器本地目录与青云对象存储中的源 PDF 严格保持只读，绝不移动、重命名或删除任何源 PDF。**

新合同 PDF 位于青云对象存储前缀 `pdf/`（环境变量 `S3_NEW_PDF_ROOT`）：支持**扁平**、**按日**或**按日+小时**。旧合同支持双模：

- **LOCAL_DIR（默认）**：Linux 服务器本地目录（默认 `/tmp/pdf`，可改 `OLD_CONTRACT_DIR`，原位只读）
- **S3_PREFIX**：青云旧合同前缀（工作台设置 `oldSourceMode=S3_PREFIX`，或环境变量 `OLD_S3_PREFIX`，原位只读）

批量**不读取 XML**。比对结果 JSON 统一写入青云对象存储 `pdf-verify/` 目录（环境变量 `S3_PREFIX`，默认 `pdf-verify/`）：

```text
s3://{bucket}/
  pdf/{policyNo}.pdf                               # 打印平台 PDF（扁平，原位保留不移动）
  pdf/{yyyy}/{MM}/{dd}/{HH}/{policyNo}.pdf         # 亦可按日+小时（原位保留不移动）
  pdf/old/...                                      # 可选：双端对象存储时的打印服务商 PDF（原位保留不移动）

  pdf-verify/                                      # 本系统比对结果输出目录（S3_PREFIX）
    {yyyy}/{mm}/{dd}/{policyNo}/
      result.json                                  # 比对成功结果（仅存结果 JSON，不复制源 PDF）
      error.json                                   # 比对异常详情（仅失败时写入）

/tmp/pdf/                                          # LOCAL_DIR 时打印服务商 PDF（原位只读，不移动不删除）
  {policyNo}.pdf
```

文件名需含合同号（优先提取连续 10–25 位数字，否则用去掉扩展名后的文件名）。同一天内新合同多小时投递时，取**最晚小时**。本地同号多份时，取**修改时间最新**的一份。

## 规则摘要

- 配对键：新合同当天日期 + 合同号，对上旧合同的合同号。
- **旧 PDF 与新 PDF 都必须有**才进入比对。缺一侧记为 `SKIPPED` + `pairing_state=WAITING_PAIR`，下一轮手动/定时跑批会跨批补齐并标 `REPAIRED`。
- **未变更已核对自动去重**：由于源 PDF 始终保留在原目录，扫描时自动计算双端文件指纹（本地 SHA256 + 对象存储 ETag/文件大小）；若同一合同号的新旧 PDF 均未变化且已有未删除的成功核对记录，后续跑批自动跳过，避免重复比对；任一侧 PDF 更新后会自动触发新一轮复测。
- **不做 XML 对比**，也不扫描 `ppf/xml/`。`pdf/old/` 仅在旧件模式为 `S3_PREFIX` 时扫描。
- 批量与手工保存前都会做**核心字段终验**（AI 优先，未配置则规则降级）。
