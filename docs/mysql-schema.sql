-- Print-Platform MySQL 建表脚本
-- 适用 MySQL 8.0+。库内只存任务、台账和比对结果，不存 PDF 原件。
--
-- 存放约定：
--   新合同：青云对象存储 ppf/new/{yyyy}/{MM}/{dd}/{HH}/{合同号}.pdf
--   旧合同：本机 old-contracts/ 第一层 PDF（处理后进入 done/ 或 failed/）
--   批量核对不读取 XML。xml_* 列留给手工台账，批量写入空字符串。
--
-- 应用连接串示例：
--   DATABASE_URL=mysql+pymysql://用户:密码@主机:3306/print_platform?charset=utf8mb4
-- 未设置 DATABASE_URL 时，本地启动仍使用 SQLite（.data/print_platform.db）。

CREATE DATABASE IF NOT EXISTS print_platform
  DEFAULT CHARACTER SET utf8mb4
  DEFAULT COLLATE utf8mb4_unicode_ci;

USE print_platform;

SET NAMES utf8mb4;

-- 验证台账。手工保存与批量跑批都写这张表。
CREATE TABLE IF NOT EXISTS verification_records (
  id                  VARCHAR(32)   NOT NULL,
  created_at          DATETIME(6)   NOT NULL,
  updated_at          DATETIME(6)   NOT NULL,
  policy_no           VARCHAR(200)  NOT NULL COMMENT '保单合同号',
  prt_no              VARCHAR(200)  NOT NULL DEFAULT '',
  product_name        VARCHAR(200)  NOT NULL DEFAULT '',
  applicant_name      VARCHAR(200)  NOT NULL DEFAULT '',
  mode                VARCHAR(32)   NOT NULL COMMENT 'THREE_WAY_REAL / OLD_PDF_ONLY / NEW_PDF_ONLY / DEMO_BASELINE',
  xml_file_name       VARCHAR(200)  NOT NULL DEFAULT '' COMMENT '批量留空',
  old_pdf_file_name   VARCHAR(200)  NOT NULL DEFAULT '',
  old_pdf_page_count  INT           NOT NULL DEFAULT 0,
  new_pdf_file_name   VARCHAR(200)  NOT NULL DEFAULT '',
  new_pdf_page_count  INT           NOT NULL DEFAULT 0,
  verdict             VARCHAR(32)   NOT NULL COMMENT 'PASS / FAIL / PENDING_RETEST 等',
  reviewer            VARCHAR(200)  NOT NULL,
  notes               TEXT          NOT NULL,
  source              VARCHAR(32)   NOT NULL DEFAULT 'MANUAL' COMMENT 'MANUAL 或 BATCH_S3',
  batch_item_id       VARCHAR(32)   NULL,
  verify_engine       VARCHAR(32)   NOT NULL DEFAULT 'rule_fallback' COMMENT 'ai_final / rule_fallback / local_ocr_preview',
  deleted_at          DATETIME(6)   NULL COMMENT '软删除时间',
  deleted_by          VARCHAR(200)  NULL COMMENT '软删除操作人',
  round_no            INT           NOT NULL DEFAULT 1 COMMENT '同合同号复测轮次号',
  previous_record_id  VARCHAR(32)   NULL COMMENT '上一轮归档记录 ID',
  compare_task_id     VARCHAR(32)   NULL COMMENT '关联后端比对任务 ID',
  compare_diffs_snapshot JSON       NULL COMMENT '固化引擎差异快照与截图索引',
  stats               JSON          NOT NULL COMMENT '核对计数',
  vision_models_used  JSON          NOT NULL,
  checks_snapshot     JSON          NOT NULL COMMENT '字段核对快照',
  top_diffs_summary   JSON          NOT NULL,
  PRIMARY KEY (id),
  KEY ix_verification_records_policy_no (policy_no),
  KEY ix_verification_records_verdict (verdict),
  KEY ix_verification_records_source (source),
  KEY ix_verification_records_batch_item_id (batch_item_id),
  KEY ix_verification_records_deleted_at (deleted_at),
  KEY ix_verification_records_previous_record_id (previous_record_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
  COMMENT='验证台账';

-- 登录账号。工作台默认要求登录；会话落在 sessions。
CREATE TABLE IF NOT EXISTS users (
  id             INT           NOT NULL AUTO_INCREMENT,
  username       VARCHAR(80)   NOT NULL,
  password_hash  VARCHAR(200)  NOT NULL,
  role           VARCHAR(32)   NOT NULL DEFAULT 'reviewer',
  PRIMARY KEY (id),
  UNIQUE KEY ix_users_username (username)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
  COMMENT='用户';

CREATE TABLE IF NOT EXISTS sessions (
  token       VARCHAR(80)  NOT NULL,
  user_id     INT          NOT NULL,
  expires_at  DATETIME(6)  NOT NULL,
  PRIMARY KEY (token),
  KEY ix_sessions_user_id (user_id),
  CONSTRAINT fk_sessions_user_id FOREIGN KEY (user_id) REFERENCES users (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
  COMMENT='登录会话';

-- 一次批量跑批。
CREATE TABLE IF NOT EXISTS batch_jobs (
  id                VARCHAR(32)   NOT NULL,
  created_at        DATETIME(6)   NOT NULL,
  updated_at        DATETIME(6)   NOT NULL,
  started_at        DATETIME(6)   NULL,
  finished_at       DATETIME(6)   NULL,
  trigger           VARCHAR(32)   NOT NULL COMMENT 'MANUAL 或 SCHEDULE',
  status            VARCHAR(32)   NOT NULL COMMENT 'PENDING / RUNNING / COMPLETED / COMPLETED_WITH_ERRORS / FAILED / CANCELLING / CANCELLED / INTERRUPTED',
  s3_prefix         VARCHAR(512)  NOT NULL DEFAULT '' COMMENT '本次扫描的新合同前缀',
  total_items       INT           NOT NULL DEFAULT 0,
  success_items     INT           NOT NULL DEFAULT 0,
  failed_items      INT           NOT NULL DEFAULT 0,
  error_summary     TEXT          NOT NULL,
  name              VARCHAR(200)  NOT NULL DEFAULT '',
  job_type          VARCHAR(64)   NOT NULL DEFAULT 'CONTRACT_COMPARE',
  actor             VARCHAR(64)   NOT NULL DEFAULT 'system',
  source            VARCHAR(32)   NOT NULL DEFAULT 'QINGCLOUD',
  pending_items     INT           NOT NULL DEFAULT 0,
  running_items     INT           NOT NULL DEFAULT 0,
  skipped_items     INT           NOT NULL DEFAULT 0,
  interrupted_items INT           NOT NULL DEFAULT 0,
  diff_count        INT           NOT NULL DEFAULT 0,
  issue_count       INT           NOT NULL DEFAULT 0,
  progress          INT           NOT NULL DEFAULT 0,
  duration_ms       INT           NOT NULL DEFAULT 0,
  rules_version     VARCHAR(64)   NOT NULL DEFAULT 'batch-audit-2',
  exec_version      VARCHAR(64)   NOT NULL DEFAULT '1.0.0',
  config_json       JSON          NULL,
  idempotency_key   VARCHAR(128)  NULL,
  PRIMARY KEY (id),
  UNIQUE KEY ux_batch_jobs_idempotency (idempotency_key),
  KEY ix_batch_jobs_status (status),
  KEY ix_batch_jobs_created_at (created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
  COMMENT='批量任务';

-- 批量任务中的一份合同明细。每次扫描到的每份合同都会建行，缺一侧记为 SKIPPED。
CREATE TABLE IF NOT EXISTS batch_job_items (
  id                      VARCHAR(32)    NOT NULL,
  job_id                  VARCHAR(32)    NOT NULL,
  policy_no               VARCHAR(200)   NOT NULL,
  status                  VARCHAR(32)    NOT NULL COMMENT 'PENDING / RUNNING / SUCCESS / FAILED / SKIPPED / INTERRUPTED',
  s3_uri                  VARCHAR(1024)  NOT NULL DEFAULT '' COMMENT '新合同在对象存储中的工作前缀',
  xml_key                 VARCHAR(1024)  NOT NULL DEFAULT '' COMMENT '批量不使用，留空',
  old_pdf_key             VARCHAR(1024)  NOT NULL DEFAULT '' COMMENT '本地旧合同路径',
  new_pdf_key             VARCHAR(1024)  NOT NULL DEFAULT '' COMMENT '青云新合同对象键',
  mode                    VARCHAR(32)    NOT NULL DEFAULT '',
  verification_record_id  VARCHAR(32)    NULL,
  compare_task_id         VARCHAR(32)    NULL,
  error_message           TEXT           NOT NULL,
  created_at              DATETIME(6)    NOT NULL,
  updated_at              DATETIME(6)    NOT NULL,
  finished_at             DATETIME(6)    NULL,
  started_at              DATETIME(6)    NULL,
  duration_ms             INT            NOT NULL DEFAULT 0,
  contract_name           VARCHAR(200)   NOT NULL DEFAULT '',
  contract_version        VARCHAR(120)   NOT NULL DEFAULT '',
  old_pdf_name            VARCHAR(255)   NOT NULL DEFAULT '',
  new_pdf_name            VARCHAR(255)   NOT NULL DEFAULT '',
  old_sha256              VARCHAR(64)    NOT NULL DEFAULT '',
  new_sha256              VARCHAR(64)    NOT NULL DEFAULT '',
  old_page_count          INT            NOT NULL DEFAULT 0,
  new_page_count          INT            NOT NULL DEFAULT 0,
  diff_count              INT            NOT NULL DEFAULT 0,
  issue_count             INT            NOT NULL DEFAULT 0,
  blocker_count           INT            NOT NULL DEFAULT 0,
  major_count             INT            NOT NULL DEFAULT 0,
  minor_count             INT            NOT NULL DEFAULT 0,
  severity                VARCHAR(16)    NOT NULL DEFAULT 'none',
  skip_reason             VARCHAR(64)    NOT NULL DEFAULT '',
  outcome                 VARCHAR(32)    NOT NULL DEFAULT '',
  old_source_kind         VARCHAR(16)    NOT NULL DEFAULT 'LOCAL' COMMENT 'LOCAL 或 S3',
  pairing_state           VARCHAR(32)    NOT NULL DEFAULT 'PAIRED' COMMENT 'PAIRED / WAITING_PAIR / REPAIRED',
  repaired_by_job_id      VARCHAR(32)    NULL COMMENT '后续跨批补齐配对的任务 ID',
  source_fingerprint      VARCHAR(64)    NOT NULL DEFAULT '' COMMENT '双端源文件指纹（用于未变更合同跳过重复比对）',
  PRIMARY KEY (id),
  KEY ix_batch_job_items_job_id (job_id),
  KEY ix_batch_job_items_policy_no (policy_no),
  KEY ix_batch_job_items_status (status),
  KEY ix_batch_job_items_record_id (verification_record_id),
  KEY ix_batch_job_items_compare_task_id (compare_task_id),
  KEY ix_batch_job_items_pairing_state (pairing_state),
  CONSTRAINT fk_batch_job_items_job_id FOREIGN KEY (job_id) REFERENCES batch_jobs (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
  COMMENT='批量任务合同执行明细';

-- 批量任务执行事件与日志表。
CREATE TABLE IF NOT EXISTS batch_job_events (
  id       VARCHAR(32)  NOT NULL,
  job_id   VARCHAR(32)  NOT NULL,
  item_id  VARCHAR(32)  NULL,
  at       DATETIME(6)  NOT NULL,
  level    VARCHAR(16)  NOT NULL DEFAULT 'info',
  stage    VARCHAR(32)  NOT NULL,
  message  VARCHAR(500) NOT NULL,
  detail   TEXT         NOT NULL,
  PRIMARY KEY (id),
  KEY ix_batch_job_events_job_id (job_id),
  KEY ix_batch_job_events_item_id (item_id),
  KEY ix_batch_job_events_at (at),
  CONSTRAINT fk_batch_job_events_job_id FOREIGN KEY (job_id) REFERENCES batch_jobs (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
  COMMENT='批量任务执行事件日志';

-- 批量任务差异与问题明细表。
CREATE TABLE IF NOT EXISTS batch_job_findings (
  id                      VARCHAR(32)   NOT NULL,
  job_id                  VARCHAR(32)   NOT NULL,
  item_id                 VARCHAR(32)   NOT NULL,
  verification_record_id  VARCHAR(32)   NULL,
  compare_diff_id         VARCHAR(64)   NOT NULL DEFAULT '',
  field_key               VARCHAR(64)   NOT NULL DEFAULT '',
  field_label             VARCHAR(120)  NOT NULL DEFAULT '',
  section                 VARCHAR(120)  NOT NULL DEFAULT '',
  old_value               TEXT          NOT NULL,
  new_value               TEXT          NOT NULL,
  xml_value               TEXT          NOT NULL,
  diff_type               VARCHAR(32)   NOT NULL DEFAULT 'modified',
  severity                VARCHAR(16)   NOT NULL DEFAULT 'major',
  old_page                INT           NULL,
  new_page                INT           NULL,
  position_json           JSON          NULL,
  is_rule_exception       INT           NOT NULL DEFAULT 0,
  needs_review            INT           NOT NULL DEFAULT 1,
  basis                   TEXT          NOT NULL,
  status                  VARCHAR(16)   NOT NULL DEFAULT 'open',
  PRIMARY KEY (id),
  KEY ix_batch_job_findings_job_id (job_id),
  KEY ix_batch_job_findings_item_id (item_id),
  KEY ix_batch_job_findings_severity (severity),
  CONSTRAINT fk_batch_job_findings_job_id FOREIGN KEY (job_id) REFERENCES batch_jobs (id),
  CONSTRAINT fk_batch_job_findings_item_id FOREIGN KEY (item_id) REFERENCES batch_job_items (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
  COMMENT='批量任务差异与问题明细';

-- 打印服务商与打印平台 PDF 比对任务。原件在 .data/pdf-compare/{id}/，结果在本表。
CREATE TABLE IF NOT EXISTS pdf_compare_tasks (
  id             VARCHAR(32)    NOT NULL,
  created_at     DATETIME(6)    NOT NULL,
  updated_at     DATETIME(6)    NOT NULL,
  finished_at    DATETIME(6)    NULL,
  status         VARCHAR(32)    NOT NULL,
  verdict        VARCHAR(32)    NOT NULL DEFAULT '无法判定',
  old_file_name  VARCHAR(300)   NOT NULL DEFAULT '',
  new_file_name  VARCHAR(300)   NOT NULL DEFAULT '',
  old_size       INT            NOT NULL DEFAULT 0,
  new_size       INT            NOT NULL DEFAULT 0,
  old_sha256     VARCHAR(64)    NOT NULL DEFAULT '',
  new_sha256     VARCHAR(64)    NOT NULL DEFAULT '',
  old_path       VARCHAR(1024)  NOT NULL DEFAULT '',
  new_path       VARCHAR(1024)  NOT NULL DEFAULT '',
  error_message  TEXT           NOT NULL,
  result_json    JSON           NULL,
  reviews_json   JSON           NOT NULL,
  PRIMARY KEY (id),
  KEY ix_pdf_compare_tasks_status (status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
  COMMENT='打印服务商与打印平台 PDF 比对任务';

-- 工作台设置：关注字段、是否定时、每天时刻、扫描前缀、旧合同源模式、告警与本地原件保留天数。全表一行。
-- 前端设置页不再暴露 TTL；file_retention_days 仍由后端清理任务读取。
CREATE TABLE IF NOT EXISTS workbench_settings (
  id                  VARCHAR(32)   NOT NULL,
  updated_at          DATETIME(6)   NOT NULL,
  focus_fields        JSON          NOT NULL,
  schedule_enabled    TINYINT(1)    NOT NULL DEFAULT 0,
  schedule_time       VARCHAR(5)    NOT NULL DEFAULT '08:00',
  scan_prefix         VARCHAR(300)  NOT NULL DEFAULT '' COMMENT '空则按当天扫描青云新合同',
  old_source_mode     VARCHAR(32)   NOT NULL DEFAULT 'LOCAL_DIR' COMMENT 'LOCAL_DIR 或 S3_PREFIX',
  old_scan_prefix     VARCHAR(300)  NOT NULL DEFAULT '' COMMENT '双端对象存储时旧合同扫描前缀，留空读取环境变量 OLD_S3_PREFIX',
  alerts_json         JSON          NOT NULL,
  file_retention_days INT           NOT NULL DEFAULT 7 COMMENT '本地 PDF 原件 TTL 保留天数，0 表示关闭自动清理',
  PRIMARY KEY (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
  COMMENT='工作台设置';

-- 比对容差与差异忽略白名单：支持字段级与页码+归一化区域容差。
CREATE TABLE IF NOT EXISTS ignore_rules (
  id              VARCHAR(32)   NOT NULL,
  name            VARCHAR(200)  NOT NULL,
  rule_type       VARCHAR(32)   NOT NULL COMMENT 'field 或 region',
  template_prefix VARCHAR(120)  NOT NULL DEFAULT '',
  field_key       VARCHAR(120)  NOT NULL DEFAULT '',
  page            INT           NULL,
  x1              DOUBLE        NULL,
  y1              DOUBLE        NULL,
  x2              DOUBLE        NULL,
  y2              DOUBLE        NULL,
  tolerance       DOUBLE        NOT NULL DEFAULT 0,
  enabled         TINYINT(1)    NOT NULL DEFAULT 1,
  reason          VARCHAR(500)  NOT NULL DEFAULT '',
  created_by      VARCHAR(200)  NOT NULL DEFAULT '质检复核员',
  created_at      DATETIME(6)   NOT NULL,
  updated_at      DATETIME(6)   NOT NULL,
  PRIMARY KEY (id),
  KEY ix_ignore_rules_rule_type (rule_type),
  KEY ix_ignore_rules_enabled (enabled)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
  COMMENT='比对容差与差异忽略白名单';

-- 操作审计日志：记录台账编辑/软删/恢复/批量导出、跑批启停/续跑、白名单修改、设置修改与本地文件清理。
CREATE TABLE IF NOT EXISTS audit_logs (
  id           VARCHAR(32)   NOT NULL,
  operator     VARCHAR(200)  NOT NULL,
  action       VARCHAR(64)   NOT NULL,
  target_type  VARCHAR(64)   NOT NULL,
  target_id    VARCHAR(200)  NOT NULL,
  detail       JSON          NOT NULL,
  created_at   DATETIME(6)   NOT NULL,
  PRIMARY KEY (id),
  KEY ix_audit_logs_action (action),
  KEY ix_audit_logs_target_id (target_id),
  KEY ix_audit_logs_created_at (created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
  COMMENT='操作审计日志';

-- 更新日志 / 路线图条目。对应 /api/v1/roadmap-entries 与 RoadmapEntryRow。
CREATE TABLE IF NOT EXISTS roadmap_entries (
  id                     VARCHAR(32)   NOT NULL,
  entry_date             VARCHAR(10)   NOT NULL COMMENT 'YYYY-MM-DD',
  title                  VARCHAR(200)  NOT NULL,
  summary                TEXT          NOT NULL,
  category               VARCHAR(32)   NOT NULL DEFAULT 'feature' COMMENT 'feature / ui / engine / infra / fix',
  status                 VARCHAR(32)   NOT NULL DEFAULT 'done' COMMENT 'done / in_progress / planned',
  module                 VARCHAR(120)  NOT NULL DEFAULT '比对工作台',
  highlights_json        TEXT          NOT NULL COMMENT 'JSON 字符串数组',
  affected_paths_json    TEXT          NOT NULL COMMENT 'JSON 字符串数组',
  author                 VARCHAR(200)  NOT NULL DEFAULT '研发团队',
  created_at             DATETIME(6)   NOT NULL,
  updated_at             DATETIME(6)   NOT NULL,
  PRIMARY KEY (id),
  KEY ix_roadmap_entries_entry_date (entry_date),
  KEY ix_roadmap_entries_category (category),
  KEY ix_roadmap_entries_status (status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
  COMMENT='更新日志与路线图条目';
