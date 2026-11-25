# S3 批量验证目录约定

给上游投递与运维对齐用。完整设计见 `docs/superpowers/specs/2026-11-17-s3-batch-mysql-design.md`。

## 布局

新合同 PDF 仍按**日+小时**投到青云对象存储。旧合同放到本机目录，不上传对象存储。批量**不读取 XML**。

```text
s3://{bucket}/
  ppf/new/{yyyy}/{MM}/{dd}/{HH}/{policyNo}.pdf     # 打印平台 PDF（必有）

  print-verify/                                    # 本系统归档前缀（S3_PREFIX），只归档新合同
    work/{jobId}/{policyNo}/
      new-platform.pdf
    done/{yyyy}/{mm}/{dd}/{policyNo}/
      new-platform.pdf
      result.json
    failed/{yyyy}/{mm}/{dd}/{policyNo}/
      new-platform.pdf
      error.json

{仓库}/old-contracts/                              # 打印服务提供商 PDF（必有，可改 OLD_CONTRACT_DIR）
  {policyNo}.pdf                                   # 直接放在这一层，不要放进子目录
  done/{yyyy}/{mm}/{dd}/{policyNo}/
    old-platform.pdf
    result.json
  failed/{yyyy}/{mm}/{dd}/{policyNo}/
    old-platform.pdf
    error.json
```

文件名需含合同号（优先提取连续 10–25 位数字，否则用去掉扩展名后的文件名）。同一天内新合同多小时投递时，取**最晚小时**。本地同号多份时，取**修改时间最新**的一份。

## 规则摘要

- 配对键：新合同当天日期 + 合同号，对上本地旧合同的合同号。
- **旧 PDF 与新 PDF 都必须有**才领取。缺旧合同的新 PDF 留在青云；缺新合同的旧 PDF 留在 `old-contracts/`。
- **不做 XML 对比**，也不扫描 `ppf/old/`、`ppf/xml/`。
- 批量与手工保存前都会做**核心字段终验**（AI 优先，未配置则规则降级）。
- 处理成功后，旧合同从投递目录移到 `old-contracts/done/`，新合同移到对象存储 `done/`。失败则各自进入 `failed/`。领取前就失败（例如旧文件刚被拿走）时，新合同留在原处，下次再配。
