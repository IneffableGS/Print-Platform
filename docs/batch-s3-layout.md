# S3 批量验证目录约定

给上游投递与运维对齐用。完整设计见 `docs/superpowers/specs/2026-11-17-s3-batch-mysql-design.md`。

## 布局

默认逻辑前缀 `print-verify/`（`S3_PREFIX` 可改）。**多上游分通道入库**，归档按合同号合并：

```text
s3://{bucket}/print-verify/
  inbound/
    xml/{yyyy}/{mm}/{dd}/{policyNo}.xml       # 可选
    old-pdf/{yyyy}/{mm}/{dd}/{policyNo}.pdf   # 齐套必填
    new-pdf/{yyyy}/{mm}/{dd}/{policyNo}.pdf   # 齐套必填
  work/{jobId}/{policyNo}/                    # 跑批临时
  done/{yyyy}/{mm}/{dd}/{policyNo}/
    underwriting.xml                          # 有则保留
    old-platform.pdf
    new-platform.pdf
    result.json
  failed/{yyyy}/{mm}/{dd}/{policyNo}/
    error.json
```

## 规则摘要

- 配对键：同日 + `policyNo`（文件名）。
- **旧 PDF + 新 PDF 都必须有**才领取跑批；缺一侧继续留在 `inbound`。
- **XML 可选**；有则校验 `ContNo` 与 `policyNo` 一致。
- 领取后进 `work/`，结束进 `done/` 或 `failed/`。
