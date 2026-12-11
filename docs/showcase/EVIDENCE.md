# 汇报事实依据

核查日期为 2026 年 12 月 11 日。范围为当前工作树（基准提交 `a62365b`，含已有未提交改动）。以下证据只覆盖对应测试条件。

| 汇报事项 | 证据与口径 |
| --- | --- |
| 双版 PDF 与材料类型 | [上传控件](../../src/components/ThreeWayUploadPanel.tsx)仅接收 PDF。工作台支持自动识别、通用文档、电子保单和产品说明书。登录后可访问对比验证、批量任务和验收台账。 |
| 当前核心字段视图 | [工作台数据流](../../src/App.tsx#L487)以空 XML 初始化，优先渲染后端 `engineTask.coreChecks`。[核对工具测试](../../src/utils/pdfReconciler.test.ts)覆盖 XML、基准 PDF 和目标 PDF 的三方核对逻辑。当前手动工作台对外展示双 PDF 核对，XML 第三来源作为后续业务接入项。 |
| 差异和覆盖 | [比对引擎](../../backend/app/services/pdf_compare/engine.py)、[证据融合](../../backend/app/services/pdf_compare/fusion.py)和[裁定契约](../../backend/app/services/pdf_compare/verdict_contract.py)覆盖文本、表格、图形/图像、视觉、二维码与 PDF 对象等层次。关键证据可带页码及坐标；存在影响裁定的覆盖缺口时进入复核或无法判定。 |
| 合成保单演示 | 使用当前前端构建和本地 API，生成两张仅保费数值不同的合成保单。实测全页裁定“不一致”，原页与侧栏都能定位一处数值差异。该例界面的核心字段口径仍显示一致。两种口径分别展示，样例反映全页检测结果，未用于论证核心矩阵已捕获这项保费。截图局部仅作裁剪，无 UI 重绘。 |
| 基座辅助 | [矩阵构建与脱敏](../../backend/app/services/ai_matrix.py)、[场景客户端](../../backend/app/services/model_scene.py)、[终验](../../backend/app/services/final_verify.py)及[审计记录](../ai-matrix-audit.md)。基座辅助针对允许的脱敏核心矩阵文本，建议受确定性规则约束。逐页识别/OCR 继续在本地。真实基座服务待内网验收。 |
| 批量与调度 | [批量管道](../../backend/app/services/batch_pipeline.py)、[执行](../../backend/app/services/batch_runner.py)、[调度](../../backend/app/services/batch_scheduler.py)与[审计](../../backend/app/services/batch_audit.py)。手动和定时入口，青云对象存储和 Oracle 回传查询，配置支持 MySQL 回传及兼容路径，带配对、失败续跑与结果记录。源码与本地测试覆盖相关路径，真实来源联调以独立验收记录为准。 |
| 合成批量演示 | 使用临时 SQLite、对象存储替身和合成保单运行当前批量 API，在真实工作台打开任务结果。状态为完成，2 份材料中 1 份完成执行且检出 1 项差异，1 份缺基准文件进入待补齐。保留 [处理明细与差异截图](assets/ui-batch-results.png)。 |
| 运行与安全 | [部署手册](../DEPLOY_OFFLINE_LINUX.md)、[运行配置](../../backend/app/core/config.py)和[任务存储](../../backend/app/services/pdf_compare_store.py)。API 会话鉴权，任务结果、审计和本地证据分别持久化，默认单文档可用隔离子进程，批量按槽隔离，源 PDF 只读。 |
| 测试与状态 | 现场重跑前端 `npm test`，59 项通过。后端使用仓库虚拟环境，在内存 SQLite 与测试替身条件下重跑 `test_pdf_compare.py`、`test_ai_matrix_boundary.py`、`test_model_scene.py`、`test_oracle_batch_daily.py`，83 项通过，7 条弃用警告。另完成隔离前端构建。 |
| 验收边界 | [内网验收交接清单](../INTRANET_ACCEPTANCE_1.0.0.md)把既有离线验收状态记为 `OFFLINE_READY`，并列出真实对象存储、数据库、AI 服务、目标环境和真实保单回归检查。本次汇报取材未执行这些真实服务的验收。 |

性能、准确率、节省工时及生产覆盖率缺少本轮可核实的上线统计。汇报可说明潜在价值，量化收益依赖后续同口径业务样本与实测。
