# 对象存储批量验证目录约定

给上游投递与运维对齐用。完整设计见 `docs/superpowers/specs/2026-11-17-s3-batch-mysql-design.md`。

## 布局

新合同 PDF 投到青云对象存储前缀 `pdf/`（环境变量 `S3_NEW_PDF_ROOT`）：支持**扁平**、**按日**或**按日+小时**。旧合同支持双模：

- **LOCAL_DIR（默认）**：Linux 服务器本地目录（默认 `/tmp/pdf`，可改 `OLD_CONTRACT_DIR`）
- **S3_PREFIX**：青云旧合同前缀（工作台设置 `oldSourceMode=S3_PREFIX`，或环境变量 `OLD_S3_PREFIX`）

批量**不读取 XML**。

```text
s3://{bucket}/
  pdf/{policyNo}.pdf                               # 打印平台 PDF（扁平，常用）
  pdf/{yyyy}/{MM}/{dd}/{HH}/{policyNo}.pdf         # 亦可按日+小时
  pdf/old/...                                      # 可选：双端对象存储时的打印服务商 PDF

  print-verify/                                    # 本系统归档前缀（S3_PREFIX）
    work/{jobId}/{policyNo}/
      new-platform.pdf
      old-platform.pdf                             # 对象存储旧件模式下也会归档
    done/{yyyy}/{mm}/{dd}/{policyNo}/
      new-platform.pdf
      old-platform.pdf                             # 对象存储旧件模式
      result.json
    failed/{yyyy}/{mm}/{dd}/{policyNo}/
      new-platform.pdf
      old-platform.pdf                             # 对象存储旧件模式
      error.json

/tmp/pdf/                                          # LOCAL_DIR 时打印服务商 PDF（可改 OLD_CONTRACT_DIR）
  {policyNo}.pdf                                   # 可在子目录，但不要放进 done/failed/work/tmp
  done/{yyyy}/{mm}/{dd}/{policyNo}/
    old-platform.pdf
    result.json
  failed/{yyyy}/{mm}/{dd}/{policyNo}/
    old-platform.pdf
    error.json
```

文件名需含合同号（优先提取连续 10–25 位数字，否则用去掉扩展名后的文件名）。同一天内新合同多小时投递时，取**最晚小时**。本地同号多份时，取**修改时间最新**的一份。

## 规则摘要

- 配对键：新合同当天日期 + 合同号，对上旧合同的合同号。
- **旧 PDF 与新 PDF 都必须有**才进入比对。缺一侧记为 `SKIPPED` + `pairing_state=WAITING_PAIR`，下一轮手动/定时跑批会跨批补齐并标 `REPAIRED`。
- **不做 XML 对比**，也不扫描 `ppf/xml/`。`ppf/old/` 仅在旧件模式为 `S3_PREFIX` 时扫描。
- 批量与手工保存前都会做**核心字段终验**（AI 优先，未配置则规则降级）。
- LOCAL_DIR：成功后旧合同移入 `old-contracts/done/`，失败入 `failed/`；新合同进对象存储 `done/` / `failed/`。
- S3_PREFIX：新旧 PDF 均归档到 `print-verify/done|failed/...`。
- 领取前就失败（例如旧文件刚被拿走）时，新合同留在原处，下次再配。
