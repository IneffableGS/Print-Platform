-- ============================================================================
-- Print-Platform MySQL 8.0+ 增量升级脚本（v2 / SCHEMA_RELEASE=2026.12.09.h1）
-- 目标库：ppf（已用初始 mysql-schema.sql 建过部分/全部表的存量库）
-- ============================================================================
-- 本脚本定位（请勿当全新建库脚本用）：
--   * 数据库名固定为 ppf；库已存在；表可能已有一部分。
--   * 只做幂等增量：缺表才建、缺列才加、缺索引才加；绝不 DROP/TRUNCATE。
--   * 已有表与历史数据全部保留。
--   * 与应用 ensure_schema(SCHEMA_RELEASE) 收敛到同一契约。
--
-- 正式升级顺序：
--   1) mysqldump 备份 ppf
--   2) 本脚本（DBeaver：执行 SQL 脚本 / Alt+X；连接勾选 allowMultiQueries=true）
--   3) 重启应用，完成 round 链纠错并写入 pp_schema_meta
--
-- mysql CLI：
--   mysqldump --single-transaction --routines --triggers -u root -p ppf > backup_before_v2.sql
--   mysql -h 127.0.0.1 -P 3306 -u root -p ppf < docs/mysql-migration-v2.sql
--
-- DBeaver：
--   * 导航器先点开库 ppf；不要 CREATE DATABASE
--   * 必须「执行 SQL 脚本」(Alt+X)，不要「执行 SQL 语句」
--   * 若 1064：先单独跑 USE ppf; 再从本文件 SET NAMES 起执行
-- ============================================================================

-- 存量库 ppf：禁止在此建库/换库名
USE ppf;

SET NAMES utf8mb4;
SET @OLD_SQL_SAFE_UPDATES := @@SQL_SAFE_UPDATES;
SET SQL_SAFE_UPDATES = 0;

-- ============================================================================
-- 0a. 升级前置检查（失败则立刻中止，避免半升级继续向下执行）
-- ============================================================================
SET @pp_version := VERSION();
SET @pp_major := CAST(SUBSTRING_INDEX(@pp_version, '.', 1) AS UNSIGNED);
SET @pp_db := DATABASE();

SET @pp_preflight_sql := IF(
  @pp_db IS NULL OR @pp_db = '',
  'SIGNAL SQLSTATE ''45000'' SET MESSAGE_TEXT = ''No default database selected. Run USE ppf; first.''',
  'SELECT 1'
);
PREPARE pp_preflight_stmt FROM @pp_preflight_sql;
EXECUTE pp_preflight_stmt;
DEALLOCATE PREPARE pp_preflight_stmt;

SET @pp_preflight_sql := IF(
  @pp_db <> 'ppf',
  'SIGNAL SQLSTATE ''45000'' SET MESSAGE_TEXT = ''Target database must be ppf. Refusing to migrate other schemas.''',
  'SELECT 1'
);
PREPARE pp_preflight_stmt FROM @pp_preflight_sql;
EXECUTE pp_preflight_stmt;
DEALLOCATE PREPARE pp_preflight_stmt;

SET @pp_preflight_sql := IF(
  @pp_major < 8,
  'SIGNAL SQLSTATE ''45000'' SET MESSAGE_TEXT = ''MySQL 8.0+ required for mysql-migration-v2.''',
  'SELECT 1'
);
PREPARE pp_preflight_stmt FROM @pp_preflight_sql;
EXECUTE pp_preflight_stmt;
DEALLOCATE PREPARE pp_preflight_stmt;

-- 存量库应已有初始表；统计核心表便于执行后核对（为 0 时仍允许继续，因后续 CREATE IF NOT EXISTS 可补齐）
SET @pp_existing_core := (
  SELECT COUNT(*) FROM information_schema.TABLES
  WHERE TABLE_SCHEMA = 'ppf'
    AND TABLE_NAME IN (
      'verification_records', 'batch_jobs', 'batch_job_items', 'users',
      'workbench_settings', 'pdf_compare_tasks', 'qingcloud_pdf_downloads'
    )
);

SELECT
  @pp_db AS target_database,
  @pp_version AS mysql_version,
  @pp_existing_core AS existing_core_tables,
  '2026.12.09.h1' AS schema_release,
  'incremental_upgrade_for_existing_ppf' AS mode;


-- ============================================================================
-- 0. 幂等 DDL 辅助存储过程（脚本末尾自动清理）
-- ============================================================================
DROP PROCEDURE IF EXISTS pp_add_column_if_missing;
DROP PROCEDURE IF EXISTS pp_add_index_if_missing;
DROP PROCEDURE IF EXISTS pp_add_unique_index_if_missing;

DELIMITER $$

CREATE PROCEDURE pp_add_column_if_missing(
  IN p_table VARCHAR(64),
  IN p_column VARCHAR(64),
  IN p_ddl TEXT
)
BEGIN
  DECLARE v_table_exists INT DEFAULT 0;
  DECLARE v_col_exists INT DEFAULT 0;

  SELECT COUNT(*) INTO v_table_exists
  FROM information_schema.TABLES
  WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = p_table;

  IF v_table_exists > 0 THEN
    SELECT COUNT(*) INTO v_col_exists
    FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = DATABASE()
      AND TABLE_NAME = p_table
      AND COLUMN_NAME = p_column;

    IF v_col_exists = 0 THEN
      SET @ddl = CONCAT('ALTER TABLE `', p_table, '` ADD COLUMN `', p_column, '` ', p_ddl);
      PREPARE stmt FROM @ddl;
      EXECUTE stmt;
      DEALLOCATE PREPARE stmt;
    END IF;
  END IF;
END$$

CREATE PROCEDURE pp_add_index_if_missing(
  IN p_table VARCHAR(64),
  IN p_index VARCHAR(64),
  IN p_cols VARCHAR(255)
)
BEGIN
  DECLARE v_table_exists INT DEFAULT 0;
  DECLARE v_idx_exists INT DEFAULT 0;

  SELECT COUNT(*) INTO v_table_exists
  FROM information_schema.TABLES
  WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = p_table;

  IF v_table_exists > 0 THEN
    SELECT COUNT(*) INTO v_idx_exists
    FROM information_schema.STATISTICS
    WHERE TABLE_SCHEMA = DATABASE()
      AND TABLE_NAME = p_table
      AND INDEX_NAME = p_index;

    IF v_idx_exists = 0 THEN
      SET @ddl = CONCAT('CREATE INDEX `', p_index, '` ON `', p_table, '` (', p_cols, ')');
      PREPARE stmt FROM @ddl;
      EXECUTE stmt;
      DEALLOCATE PREPARE stmt;
    END IF;
  END IF;
END$$

CREATE PROCEDURE pp_add_unique_index_if_missing(
  IN p_table VARCHAR(64),
  IN p_index VARCHAR(64),
  IN p_cols VARCHAR(255)
)
BEGIN
  DECLARE v_table_exists INT DEFAULT 0;
  DECLARE v_idx_exists INT DEFAULT 0;

  SELECT COUNT(*) INTO v_table_exists
  FROM information_schema.TABLES
  WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = p_table;

  IF v_table_exists > 0 THEN
    SELECT COUNT(*) INTO v_idx_exists
    FROM information_schema.STATISTICS
    WHERE TABLE_SCHEMA = DATABASE()
      AND TABLE_NAME = p_table
      AND INDEX_NAME = p_index;

    IF v_idx_exists = 0 THEN
      SET @ddl = CONCAT('CREATE UNIQUE INDEX `', p_index, '` ON `', p_table, '` (', p_cols, ')');
      PREPARE stmt FROM @ddl;
      EXECUTE stmt;
      DEALLOCATE PREPARE stmt;
    END IF;
  END IF;
END$$

DELIMITER ;

-- ============================================================================
-- 1. 补齐缺失表（CREATE TABLE IF NOT EXISTS）
--    已在 ppf 中建过的表：整段跳过，结构和数据均不动。
--    仅当初始 SQL 未覆盖的表（如较新的 qingcloud_pdf_downloads / roadmap_entries）才会新建。
-- ============================================================================
CREATE TABLE IF NOT EXISTS verification_records (
  id                     VARCHAR(32)   NOT NULL,
  created_at             DATETIME(6)   NOT NULL,
  updated_at             DATETIME(6)   NOT NULL,
  policy_no              VARCHAR(200)  NOT NULL COMMENT '保单合同号',
  document_type          VARCHAR(64)   NOT NULL DEFAULT 'policy_contract' COMMENT '文档类型（policy_contract / product_manual / generic_doc）',
  document_key           VARCHAR(255)  NOT NULL DEFAULT '' COMMENT '通用文档主键（保单合同默认同 policy_no）',
  prt_no                 VARCHAR(200)  NOT NULL DEFAULT '',
  product_name           VARCHAR(200)  NOT NULL DEFAULT '',
  applicant_name         VARCHAR(200)  NOT NULL DEFAULT '',
  mode                   VARCHAR(32)   NOT NULL COMMENT 'THREE_WAY_REAL / OLD_PDF_ONLY / NEW_PDF_ONLY / DEMO_BASELINE',
  xml_file_name          VARCHAR(200)  NOT NULL DEFAULT '' COMMENT '批量留空',
  old_pdf_file_name      VARCHAR(200)  NOT NULL DEFAULT '',
  old_pdf_page_count     INT           NOT NULL DEFAULT 0,
  new_pdf_file_name      VARCHAR(200)  NOT NULL DEFAULT '',
  new_pdf_page_count     INT           NOT NULL DEFAULT 0,
  verdict                VARCHAR(32)   NOT NULL COMMENT 'PASS / FAIL / PENDING_RETEST 等',
  reviewer               VARCHAR(200)  NOT NULL,
  notes                  TEXT          NOT NULL,
  source                 VARCHAR(32)   NOT NULL DEFAULT 'MANUAL' COMMENT 'MANUAL 或 BATCH_S3',
  batch_item_id          VARCHAR(32)   NULL,
  verify_engine          VARCHAR(32)   NOT NULL DEFAULT 'rule_fallback' COMMENT 'ai_final / rule_fallback / local_ocr_preview',
  deleted_at             DATETIME(6)   NULL COMMENT '软删除时间',
  deleted_by             VARCHAR(200)  NULL COMMENT '软删除操作人',
  round_no               INT           NOT NULL DEFAULT 1 COMMENT '同合同号复测轮次号',
  previous_record_id     VARCHAR(32)   NULL COMMENT '上一轮归档记录 ID',
  compare_task_id        VARCHAR(32)   NULL COMMENT '关联后端比对任务 ID',
  compare_diffs_snapshot JSON          NULL COMMENT '固化引擎差异快照与截图索引',
  stats                  JSON          NOT NULL COMMENT '核对计数',
  vision_models_used     JSON          NOT NULL,
  checks_snapshot        JSON          NOT NULL COMMENT '字段核对快照',
  top_diffs_summary      JSON          NOT NULL,
  PRIMARY KEY (id),
  KEY ix_verification_records_policy_no (policy_no),
  KEY ix_verification_records_document_type (document_type),
  KEY ix_verification_records_document_key (document_key),
  KEY ix_verification_records_verdict (verdict),
  KEY ix_verification_records_source (source),
  KEY ix_verification_records_batch_item_id (batch_item_id),
  KEY ix_verification_records_deleted_at (deleted_at),
  KEY ix_verification_records_previous_record_id (previous_record_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
  COMMENT='验证台账';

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

CREATE TABLE IF NOT EXISTS batch_jobs (
  id                VARCHAR(32)   NOT NULL,
  created_at        DATETIME(6)   NOT NULL,
  updated_at        DATETIME(6)   NOT NULL,
  started_at        DATETIME(6)   NULL,
  finished_at       DATETIME(6)   NULL,
  `trigger`         VARCHAR(32)   NOT NULL COMMENT 'MANUAL 或 SCHEDULE',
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
  config_json       JSON          NOT NULL,
  idempotency_key   VARCHAR(128)  NULL,
  PRIMARY KEY (id),
  UNIQUE KEY ux_batch_jobs_idempotency (idempotency_key),
  KEY ix_batch_jobs_status (status),
  KEY ix_batch_jobs_created_at (created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
  COMMENT='批量任务';

CREATE TABLE IF NOT EXISTS batch_job_items (
  id                      VARCHAR(32)    NOT NULL,
  job_id                  VARCHAR(32)    NOT NULL,
  policy_no               VARCHAR(200)   NOT NULL,
  status                  VARCHAR(32)    NOT NULL COMMENT 'PENDING / RUNNING / SUCCESS / FAILED / SKIPPED / INTERRUPTED',
  s3_uri                  VARCHAR(1024)  NOT NULL DEFAULT '' COMMENT '新合同在对象存储中的工作前缀',
  xml_key                 VARCHAR(1024)  NOT NULL DEFAULT '' COMMENT '批量不使用，留空',
  old_pdf_key             VARCHAR(1024)  NOT NULL DEFAULT '' COMMENT '旧合同对象键或本地旧合同路径',
  new_pdf_key             VARCHAR(1024)  NOT NULL DEFAULT '' COMMENT '新合同对象键或来源标识',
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
  new_source_kind         VARCHAR(16)    NOT NULL DEFAULT 'S3' COMMENT 'S3 / MYSQL_URL / ORACLE_URL',
  new_pdf_url             VARCHAR(2048)  NOT NULL DEFAULT '' COMMENT 'MySQL pub_email_send.EDOR_URL（或 Oracle）下载地址',
  new_pdf_local_path      VARCHAR(1024)  NOT NULL DEFAULT '' COMMENT '服务器本地保存的打印商回传 PDF 路径（按保单号命名）',
  oracle_match_count      INT            NOT NULL DEFAULT 0 COMMENT 'pub_email_send 命中的记录条数',
  download_attempts       INT            NOT NULL DEFAULT 0 COMMENT '打印商回传 PDF 下载尝试次数',
  download_http_status    INT            NULL COMMENT '打印商回传 PDF 下载最终 HTTP 状态码',
  pairing_state           VARCHAR(32)    NOT NULL DEFAULT 'PAIRED' COMMENT 'PAIRED / WAITING_PAIR / REPAIRED',
  repaired_by_job_id      VARCHAR(32)    NULL COMMENT '后续跨批补齐配对的任务 ID',
  source_fingerprint      VARCHAR(64)    NOT NULL DEFAULT '' COMMENT '双端源文件指纹（用于未变更合同跳过重复比对）',
  qingcloud_object_identity VARCHAR(64)  NOT NULL DEFAULT '' COMMENT '青云对象可靠标识 SHA256(bucket|key|etag|size)',
  qingcloud_local_path    VARCHAR(1024)  NOT NULL DEFAULT '' COMMENT '青云电子保单本地缓存落盘路径',
  qingcloud_reused        INT            NOT NULL DEFAULT 0 COMMENT '是否复用已下载的青云本地缓存（1=复用跳过下载，0=新下载）',
  PRIMARY KEY (id),
  KEY ix_batch_job_items_job_id (job_id),
  KEY ix_batch_job_items_policy_no (policy_no),
  KEY ix_batch_job_items_status (status),
  KEY ix_batch_job_items_record_id (verification_record_id),
  KEY ix_batch_job_items_compare_task_id (compare_task_id),
  KEY ix_batch_job_items_pairing_state (pairing_state),
  KEY ix_batch_job_items_qc_identity (qingcloud_object_identity),
  CONSTRAINT fk_batch_job_items_job_id FOREIGN KEY (job_id) REFERENCES batch_jobs (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
  COMMENT='批量任务合同执行明细';

-- [间隔调度与青云去重改造新增] 青云对象存储电子保单下载去重与本地缓存台账
CREATE TABLE IF NOT EXISTS qingcloud_pdf_downloads (
  id                VARCHAR(32)    NOT NULL,
  object_identity   VARCHAR(64)    NOT NULL COMMENT 'SHA256(bucket|object_key|etag|file_size) 对象可靠唯一标识',
  bucket            VARCHAR(128)   NOT NULL DEFAULT '',
  object_key        VARCHAR(1024)  NOT NULL COMMENT '青云对象完整路径（如 ppf/new/12/08/09/8808xxx.pdf）',
  object_key_hash   VARCHAR(64)    NOT NULL COMMENT 'SHA256(object_key) 用于索引定位',
  etag              VARCHAR(128)   NOT NULL DEFAULT '' COMMENT '青云对象 ETag',
  file_size         BIGINT         NOT NULL DEFAULT 0 COMMENT '对象字节大小',
  last_modified     VARCHAR(64)    NOT NULL DEFAULT '' COMMENT '对象最后修改时间 ISO8601',
  file_name         VARCHAR(255)   NOT NULL DEFAULT '' COMMENT '提取的 PDF 文件名',
  policy_no         VARCHAR(200)   NOT NULL COMMENT '提取的保单号/保单标识',
  scan_date         VARCHAR(10)    NOT NULL DEFAULT '' COMMENT '所属业务扫描日期 YYYY-MM-DD',
  local_path        VARCHAR(1024)  NOT NULL DEFAULT '' COMMENT '本地落盘缓存路径',
  sha256            VARCHAR(64)    NOT NULL DEFAULT '' COMMENT '下载后校验的文件内容 SHA256',
  page_count        INT            NOT NULL DEFAULT 0 COMMENT 'PDF 页数',
  status            VARCHAR(32)    NOT NULL DEFAULT 'DOWNLOADED' COMMENT 'DOWNLOADED / FAILED',
  first_job_id      VARCHAR(32)    NULL COMMENT '首次下载所属批量任务 ID',
  last_job_id       VARCHAR(32)    NULL COMMENT '最近一次引用/核对所属批量任务 ID',
  error_message     TEXT           NOT NULL,
  created_at        DATETIME(6)    NOT NULL,
  updated_at        DATETIME(6)    NOT NULL,
  downloaded_at     DATETIME(6)    NULL COMMENT '最近一次成功下载完成时间',
  PRIMARY KEY (id),
  UNIQUE KEY ux_qingcloud_pdf_downloads_identity (object_identity),
  KEY ix_qingcloud_pdf_downloads_key_hash (object_key_hash),
  KEY ix_qingcloud_pdf_downloads_policy_no (policy_no),
  KEY ix_qingcloud_pdf_downloads_scan_date (scan_date),
  KEY ix_qingcloud_pdf_downloads_status (status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
  COMMENT='青云电子保单下载去重与本地缓存台账';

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
  position_json           JSON          NOT NULL,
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

CREATE TABLE IF NOT EXISTS workbench_settings (
  id                        VARCHAR(32)   NOT NULL,
  updated_at                DATETIME(6)   NOT NULL,
  focus_fields              JSON          NOT NULL,
  schedule_enabled          TINYINT(1)    NOT NULL DEFAULT 0,
  schedule_time             VARCHAR(5)    NOT NULL DEFAULT '08:00' COMMENT '每日首次执行时间 HH:MM',
  schedule_interval_minutes INT           NOT NULL DEFAULT 60 COMMENT '执行间隔（分钟，1-1440；1440 表示每天仅执行一次）',
  scan_prefix               VARCHAR(300)  NOT NULL DEFAULT '' COMMENT '空则按当天扫描青云 ppf/new/mm/dd/',
  old_source_mode     VARCHAR(32)   NOT NULL DEFAULT 'LOCAL_DIR' COMMENT 'LOCAL_DIR 或 S3_PREFIX',
  old_scan_prefix     VARCHAR(300)  NOT NULL DEFAULT '' COMMENT '双端对象存储时旧合同扫描前缀，留空读取环境变量 OLD_S3_PREFIX',
  alerts_json         JSON          NOT NULL,
  llm_assist_json     JSON          NOT NULL COMMENT 'LLM 辅助复核护栏配置',
  file_retention_days INT           NOT NULL DEFAULT 7 COMMENT '本地 PDF 原件 TTL 保留天数，0 表示关闭自动清理',
  PRIMARY KEY (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
  COMMENT='工作台设置';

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

-- [新增表] 2026-11-26 更新日志 / 路线图条目表（早于 012715f 的旧库可能缺失此表）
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

-- ============================================================================
-- 2. 新增字段（逐表幂等补齐；兼容从任意历史版本升级至当前版本）
-- ============================================================================

-- 2.1 verification_records 增量字段
CALL pp_add_column_if_missing('verification_records', 'source', "VARCHAR(32) NOT NULL DEFAULT 'MANUAL' COMMENT 'MANUAL 或 BATCH_S3'");
CALL pp_add_column_if_missing('verification_records', 'batch_item_id', "VARCHAR(32) NULL");
CALL pp_add_column_if_missing('verification_records', 'verify_engine', "VARCHAR(32) NOT NULL DEFAULT 'rule_fallback' COMMENT 'ai_final / rule_fallback / local_ocr_preview'");
CALL pp_add_column_if_missing('verification_records', 'deleted_at', "DATETIME(6) NULL COMMENT '软删除时间'");
CALL pp_add_column_if_missing('verification_records', 'deleted_by', "VARCHAR(200) NULL COMMENT '软删除操作人'");
CALL pp_add_column_if_missing('verification_records', 'round_no', "INT NOT NULL DEFAULT 1 COMMENT '同合同号复测轮次号'");
CALL pp_add_column_if_missing('verification_records', 'previous_record_id', "VARCHAR(32) NULL COMMENT '上一轮归档记录 ID'");
CALL pp_add_column_if_missing('verification_records', 'compare_task_id', "VARCHAR(32) NULL COMMENT '关联后端比对任务 ID'");
CALL pp_add_column_if_missing('verification_records', 'compare_diffs_snapshot', "JSON NULL COMMENT '固化引擎差异快照与截图索引'");
-- [Track B1 新增] 通用文档类型与文档主键（此前 docs/mysql-schema.sql 遗漏）
CALL pp_add_column_if_missing('verification_records', 'document_type', "VARCHAR(64) NOT NULL DEFAULT 'policy_contract' COMMENT '文档类型（policy_contract / product_manual / generic_doc）'");
CALL pp_add_column_if_missing('verification_records', 'document_key', "VARCHAR(255) NOT NULL DEFAULT '' COMMENT '通用文档主键（保单合同默认同 policy_no）'");

-- 2.2 batch_jobs 增量字段
CALL pp_add_column_if_missing('batch_jobs', 'name', "VARCHAR(200) NOT NULL DEFAULT ''");
CALL pp_add_column_if_missing('batch_jobs', 'job_type', "VARCHAR(64) NOT NULL DEFAULT 'CONTRACT_COMPARE'");
CALL pp_add_column_if_missing('batch_jobs', 'actor', "VARCHAR(64) NOT NULL DEFAULT 'system'");
CALL pp_add_column_if_missing('batch_jobs', 'source', "VARCHAR(32) NOT NULL DEFAULT 'QINGCLOUD'");
CALL pp_add_column_if_missing('batch_jobs', 'pending_items', "INT NOT NULL DEFAULT 0");
CALL pp_add_column_if_missing('batch_jobs', 'running_items', "INT NOT NULL DEFAULT 0");
CALL pp_add_column_if_missing('batch_jobs', 'skipped_items', "INT NOT NULL DEFAULT 0");
CALL pp_add_column_if_missing('batch_jobs', 'interrupted_items', "INT NOT NULL DEFAULT 0");
CALL pp_add_column_if_missing('batch_jobs', 'diff_count', "INT NOT NULL DEFAULT 0");
CALL pp_add_column_if_missing('batch_jobs', 'issue_count', "INT NOT NULL DEFAULT 0");
CALL pp_add_column_if_missing('batch_jobs', 'progress', "INT NOT NULL DEFAULT 0");
CALL pp_add_column_if_missing('batch_jobs', 'duration_ms', "INT NOT NULL DEFAULT 0");
CALL pp_add_column_if_missing('batch_jobs', 'rules_version', "VARCHAR(64) NOT NULL DEFAULT 'batch-audit-2'");
CALL pp_add_column_if_missing('batch_jobs', 'exec_version', "VARCHAR(64) NOT NULL DEFAULT '1.0.0'");
CALL pp_add_column_if_missing('batch_jobs', 'config_json', "JSON NULL COMMENT 'backfill then NOT NULL'");
CALL pp_add_column_if_missing('batch_jobs', 'idempotency_key', "VARCHAR(128) NULL");

-- 2.3 batch_job_items 增量字段
CALL pp_add_column_if_missing('batch_job_items', 'started_at', "DATETIME(6) NULL");
CALL pp_add_column_if_missing('batch_job_items', 'duration_ms', "INT NOT NULL DEFAULT 0");
CALL pp_add_column_if_missing('batch_job_items', 'contract_name', "VARCHAR(200) NOT NULL DEFAULT ''");
CALL pp_add_column_if_missing('batch_job_items', 'contract_version', "VARCHAR(120) NOT NULL DEFAULT ''");
CALL pp_add_column_if_missing('batch_job_items', 'old_pdf_name', "VARCHAR(255) NOT NULL DEFAULT ''");
CALL pp_add_column_if_missing('batch_job_items', 'new_pdf_name', "VARCHAR(255) NOT NULL DEFAULT ''");
CALL pp_add_column_if_missing('batch_job_items', 'old_sha256', "VARCHAR(64) NOT NULL DEFAULT ''");
CALL pp_add_column_if_missing('batch_job_items', 'new_sha256', "VARCHAR(64) NOT NULL DEFAULT ''");
CALL pp_add_column_if_missing('batch_job_items', 'old_page_count', "INT NOT NULL DEFAULT 0");
CALL pp_add_column_if_missing('batch_job_items', 'new_page_count', "INT NOT NULL DEFAULT 0");
CALL pp_add_column_if_missing('batch_job_items', 'diff_count', "INT NOT NULL DEFAULT 0");
CALL pp_add_column_if_missing('batch_job_items', 'issue_count', "INT NOT NULL DEFAULT 0");
CALL pp_add_column_if_missing('batch_job_items', 'blocker_count', "INT NOT NULL DEFAULT 0");
CALL pp_add_column_if_missing('batch_job_items', 'major_count', "INT NOT NULL DEFAULT 0");
CALL pp_add_column_if_missing('batch_job_items', 'minor_count', "INT NOT NULL DEFAULT 0");
CALL pp_add_column_if_missing('batch_job_items', 'severity', "VARCHAR(16) NOT NULL DEFAULT 'none'");
CALL pp_add_column_if_missing('batch_job_items', 'skip_reason', "VARCHAR(64) NOT NULL DEFAULT ''");
CALL pp_add_column_if_missing('batch_job_items', 'outcome', "VARCHAR(32) NOT NULL DEFAULT ''");
CALL pp_add_column_if_missing('batch_job_items', 'compare_task_id', "VARCHAR(32) NULL");
CALL pp_add_column_if_missing('batch_job_items', 'old_source_kind', "VARCHAR(16) NOT NULL DEFAULT 'LOCAL' COMMENT 'LOCAL 或 S3'");
CALL pp_add_column_if_missing('batch_job_items', 'pairing_state', "VARCHAR(32) NOT NULL DEFAULT 'PAIRED' COMMENT 'PAIRED / WAITING_PAIR / REPAIRED'");
CALL pp_add_column_if_missing('batch_job_items', 'repaired_by_job_id', "VARCHAR(32) NULL COMMENT '后续跨批补齐配对的任务 ID'");
-- [0f1d647 新增] 双端源文件指纹（跳过未变更合同重复比对）
CALL pp_add_column_if_missing('batch_job_items', 'source_fingerprint', "VARCHAR(64) NOT NULL DEFAULT '' COMMENT '双端源文件指纹（用于未变更合同跳过重复比对）'");
-- [QingCloud + Oracle 管道新增] 6 个新平台 PDF 下载与 Oracle 查询追踪字段
CALL pp_add_column_if_missing('batch_job_items', 'new_source_kind', "VARCHAR(16) NOT NULL DEFAULT 'S3' COMMENT 'S3 或 ORACLE_URL'");
CALL pp_add_column_if_missing('batch_job_items', 'new_pdf_url', "VARCHAR(2048) NOT NULL DEFAULT '' COMMENT 'Oracle PUB_EMAIL_SEND.EDOR_URL 下载地址'");
CALL pp_add_column_if_missing('batch_job_items', 'new_pdf_local_path', "VARCHAR(1024) NOT NULL DEFAULT '' COMMENT '服务器本地保存的新平台 PDF 路径'");
CALL pp_add_column_if_missing('batch_job_items', 'oracle_match_count', "INT NOT NULL DEFAULT 0 COMMENT 'Oracle 命中的记录条数'");
CALL pp_add_column_if_missing('batch_job_items', 'download_attempts', "INT NOT NULL DEFAULT 0 COMMENT '打印商回传 PDF 下载尝试次数'");
CALL pp_add_column_if_missing('batch_job_items', 'download_http_status', "INT NULL COMMENT '打印商回传 PDF 下载最终 HTTP 状态码'");
-- [青云下载去重与 MySQL pub_email_send 改造新增] 3 个青云缓存追踪字段
CALL pp_add_column_if_missing('batch_job_items', 'qingcloud_object_identity', "VARCHAR(64) NOT NULL DEFAULT '' COMMENT '青云对象可靠标识 SHA256(bucket|key|etag|size)'");
CALL pp_add_column_if_missing('batch_job_items', 'qingcloud_local_path', "VARCHAR(1024) NOT NULL DEFAULT '' COMMENT '青云电子保单本地缓存落盘路径'");
CALL pp_add_column_if_missing('batch_job_items', 'qingcloud_reused', "INT NOT NULL DEFAULT 0 COMMENT '是否复用已下载的青云本地缓存（1=复用，0=新下载）'");

-- 2.4 batch_job_findings 增量字段
CALL pp_add_column_if_missing('batch_job_findings', 'compare_diff_id', "VARCHAR(64) NOT NULL DEFAULT ''");
CALL pp_add_column_if_missing('batch_job_findings', 'old_page', "INT NULL");
CALL pp_add_column_if_missing('batch_job_findings', 'new_page', "INT NULL");
CALL pp_add_column_if_missing('batch_job_findings', 'position_json', "JSON NULL COMMENT 'backfill then NOT NULL'");
CALL pp_add_column_if_missing('batch_job_findings', 'is_rule_exception', "INT NOT NULL DEFAULT 0");

-- 2.5 workbench_settings 增量字段
CALL pp_add_column_if_missing('workbench_settings', 'old_source_mode', "VARCHAR(32) NOT NULL DEFAULT 'LOCAL_DIR' COMMENT 'LOCAL_DIR 或 S3_PREFIX'");
CALL pp_add_column_if_missing('workbench_settings', 'old_scan_prefix', "VARCHAR(300) NOT NULL DEFAULT '' COMMENT '双端对象存储时旧合同扫描前缀，留空读取环境变量 OLD_S3_PREFIX'");
CALL pp_add_column_if_missing('workbench_settings', 'alerts_json', "JSON NULL COMMENT 'backfill then NOT NULL'");
CALL pp_add_column_if_missing('workbench_settings', 'file_retention_days', "INT NOT NULL DEFAULT 7 COMMENT '本地 PDF 原件 TTL 保留天数，0 表示关闭自动清理'");
-- [Track B2/B3 新增] LLM 辅助复核护栏配置（此前 docs/mysql-schema.sql 遗漏）
CALL pp_add_column_if_missing('workbench_settings', 'llm_assist_json', "JSON NULL COMMENT 'LLM 辅助复核护栏配置；backfill then NOT NULL'");
-- [间隔调度改造新增] 执行间隔（分钟）
CALL pp_add_column_if_missing('workbench_settings', 'schedule_interval_minutes', "INT NOT NULL DEFAULT 60 COMMENT '执行间隔（分钟，1-1440；1440 表示每天仅执行一次）'");

-- ============================================================================
-- 3. 修改字段默认值 / 注释对齐（仅调整元数据，绝不截断或覆盖已有行数据）
-- ============================================================================
ALTER TABLE batch_jobs
  MODIFY COLUMN rules_version VARCHAR(64) NOT NULL DEFAULT 'batch-audit-2';

ALTER TABLE batch_job_items
  MODIFY COLUMN old_pdf_key VARCHAR(1024) NOT NULL DEFAULT '' COMMENT '旧合同对象键或本地旧合同路径',
  MODIFY COLUMN new_pdf_key VARCHAR(1024) NOT NULL DEFAULT '' COMMENT '新合同对象键或来源标识';

ALTER TABLE pdf_compare_tasks
  COMMENT='打印服务商与打印平台 PDF 比对任务';

-- ============================================================================
-- 4. 新增索引与唯一约束（幂等创建）
-- ============================================================================
CALL pp_add_index_if_missing('verification_records', 'ix_verification_records_policy_no', 'policy_no');
CALL pp_add_index_if_missing('verification_records', 'ix_verification_records_document_type', 'document_type');
CALL pp_add_index_if_missing('verification_records', 'ix_verification_records_document_key', 'document_key');
CALL pp_add_index_if_missing('verification_records', 'ix_verification_records_verdict', 'verdict');
CALL pp_add_index_if_missing('verification_records', 'ix_verification_records_source', 'source');
CALL pp_add_index_if_missing('verification_records', 'ix_verification_records_batch_item_id', 'batch_item_id');
CALL pp_add_index_if_missing('verification_records', 'ix_verification_records_deleted_at', 'deleted_at');
CALL pp_add_index_if_missing('verification_records', 'ix_verification_records_previous_record_id', 'previous_record_id');

-- 4a. 唯一索引重复键预检（存在重复则 SIGNAL，避免半升级）
SET @pp_dup_idem := (
  SELECT COUNT(*) FROM (
    SELECT idempotency_key
    FROM batch_jobs
    WHERE idempotency_key IS NOT NULL AND idempotency_key <> ''
    GROUP BY idempotency_key
    HAVING COUNT(*) > 1
  ) d
);
SET @pp_preflight_sql := IF(
  @pp_dup_idem > 0,
  'SIGNAL SQLSTATE ''45000'' SET MESSAGE_TEXT = ''Duplicate batch_jobs.idempotency_key; clean before unique index.''',
  'SELECT 1'
);
PREPARE pp_preflight_stmt FROM @pp_preflight_sql;
EXECUTE pp_preflight_stmt;
DEALLOCATE PREPARE pp_preflight_stmt;

SET @pp_qc_exists := (
  SELECT COUNT(*) FROM information_schema.TABLES
  WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'qingcloud_pdf_downloads'
);
SET @pp_dup_qc := 0;
SET @pp_qc_sql := IF(
  @pp_qc_exists > 0,
  'SELECT COUNT(*) INTO @pp_dup_qc FROM (SELECT object_identity FROM qingcloud_pdf_downloads GROUP BY object_identity HAVING COUNT(*) > 1) d',
  'SET @pp_dup_qc := 0'
);
PREPARE pp_qc_stmt FROM @pp_qc_sql;
EXECUTE pp_qc_stmt;
DEALLOCATE PREPARE pp_qc_stmt;

SET @pp_preflight_sql := IF(
  @pp_dup_qc > 0,
  'SIGNAL SQLSTATE ''45000'' SET MESSAGE_TEXT = ''Duplicate qingcloud_pdf_downloads.object_identity; clean before unique index.''',
  'SELECT 1'
);
PREPARE pp_preflight_stmt FROM @pp_preflight_sql;
EXECUTE pp_preflight_stmt;
DEALLOCATE PREPARE pp_preflight_stmt;

CALL pp_add_unique_index_if_missing('batch_jobs', 'ux_batch_jobs_idempotency', 'idempotency_key');
CALL pp_add_index_if_missing('batch_jobs', 'ix_batch_jobs_status', 'status');
CALL pp_add_index_if_missing('batch_jobs', 'ix_batch_jobs_created_at', 'created_at');

CALL pp_add_index_if_missing('batch_job_items', 'ix_batch_job_items_job_id', 'job_id');
CALL pp_add_index_if_missing('batch_job_items', 'ix_batch_job_items_policy_no', 'policy_no');
CALL pp_add_index_if_missing('batch_job_items', 'ix_batch_job_items_status', 'status');
CALL pp_add_index_if_missing('batch_job_items', 'ix_batch_job_items_record_id', 'verification_record_id');
CALL pp_add_index_if_missing('batch_job_items', 'ix_batch_job_items_compare_task_id', 'compare_task_id');
CALL pp_add_index_if_missing('batch_job_items', 'ix_batch_job_items_pairing_state', 'pairing_state');
CALL pp_add_index_if_missing('batch_job_items', 'ix_batch_job_items_qc_identity', 'qingcloud_object_identity');

CALL pp_add_unique_index_if_missing('qingcloud_pdf_downloads', 'ux_qingcloud_pdf_downloads_identity', 'object_identity');
CALL pp_add_index_if_missing('qingcloud_pdf_downloads', 'ix_qingcloud_pdf_downloads_key_hash', 'object_key_hash');
CALL pp_add_index_if_missing('qingcloud_pdf_downloads', 'ix_qingcloud_pdf_downloads_policy_no', 'policy_no');
CALL pp_add_index_if_missing('qingcloud_pdf_downloads', 'ix_qingcloud_pdf_downloads_scan_date', 'scan_date');
CALL pp_add_index_if_missing('qingcloud_pdf_downloads', 'ix_qingcloud_pdf_downloads_status', 'status');

CALL pp_add_index_if_missing('ignore_rules', 'ix_ignore_rules_rule_type', 'rule_type');
CALL pp_add_index_if_missing('ignore_rules', 'ix_ignore_rules_enabled', 'enabled');

CALL pp_add_index_if_missing('audit_logs', 'ix_audit_logs_action', 'action');
CALL pp_add_index_if_missing('audit_logs', 'ix_audit_logs_target_id', 'target_id');
CALL pp_add_index_if_missing('audit_logs', 'ix_audit_logs_created_at', 'created_at');

CALL pp_add_index_if_missing('roadmap_entries', 'ix_roadmap_entries_entry_date', 'entry_date');
CALL pp_add_index_if_missing('roadmap_entries', 'ix_roadmap_entries_category', 'category');
CALL pp_add_index_if_missing('roadmap_entries', 'ix_roadmap_entries_status', 'status');

-- ============================================================================
-- 5. 废弃 / 兼容保留字段说明（当前版本严禁删除以下字段）
-- ============================================================================
--   * verification_records.xml_file_name : 批量任务留空，但手工三路比对台账仍读写此字段。
--   * batch_job_items.xml_key            : 保留空字符串兼容历史行与审计导出。
--   * batch_job_items.old_source_kind    : 同时兼容 LOCAL 与 S3 两种旧合同来源。
--   * workbench_settings.file_retention_days : 前端设置页已隐藏，但后端定时清理任务仍读取。
--   * batch_jobs.s3_prefix               : 兼容旧字段名，实际承载本次扫描前缀。

-- ============================================================================
-- 6. 幂等数据迁移与历史空值回填（仅填充 NULL 或空串，不覆盖有效业务数据）
-- ============================================================================
UPDATE verification_records
SET document_type = 'policy_contract'
WHERE document_type IS NULL OR document_type = '';

UPDATE verification_records
SET document_key = policy_no
WHERE (document_key IS NULL OR document_key = '')
  AND policy_no IS NOT NULL
  AND policy_no <> '';

UPDATE workbench_settings
SET alerts_json = JSON_OBJECT()
WHERE alerts_json IS NULL;

UPDATE workbench_settings
SET llm_assist_json = JSON_OBJECT()
WHERE llm_assist_json IS NULL;

UPDATE batch_jobs
SET config_json = JSON_OBJECT()
WHERE config_json IS NULL;

UPDATE batch_job_findings
SET position_json = JSON_OBJECT()
WHERE position_json IS NULL;

UPDATE verification_records
SET vision_models_used = JSON_ARRAY()
WHERE vision_models_used IS NULL;

UPDATE verification_records
SET checks_snapshot = JSON_OBJECT()
WHERE checks_snapshot IS NULL;

UPDATE verification_records
SET top_diffs_summary = JSON_ARRAY()
WHERE top_diffs_summary IS NULL;

-- =============================================================================
-- 6b. JSON 空值回填后收紧为 NOT NULL（与 ORM / ensure_schema 契约对齐）
-- =============================================================================
ALTER TABLE batch_jobs
  MODIFY COLUMN config_json JSON NOT NULL;

ALTER TABLE batch_job_findings
  MODIFY COLUMN position_json JSON NOT NULL;

ALTER TABLE workbench_settings
  MODIFY COLUMN alerts_json JSON NOT NULL,
  MODIFY COLUMN llm_assist_json JSON NOT NULL COMMENT 'LLM 辅助复核护栏配置';

-- =============================================================================
-- 6c. Schema 版本元数据（与 ensure_schema SCHEMA_RELEASE 对齐）
-- =============================================================================
CREATE TABLE IF NOT EXISTS pp_schema_meta (
  meta_key    VARCHAR(64)   NOT NULL,
  meta_value  VARCHAR(255)  NOT NULL,
  updated_at  DATETIME(6)   NOT NULL,
  PRIMARY KEY (meta_key)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
  COMMENT='Schema 升级状态与版本标记（与 ensure_schema SCHEMA_RELEASE 对齐）';

INSERT INTO pp_schema_meta (meta_key, meta_value, updated_at)
VALUES ('schema_release', '2026.12.09.h1', NOW(6))
ON DUPLICATE KEY UPDATE meta_value = VALUES(meta_value), updated_at = VALUES(updated_at);

INSERT INTO pp_schema_meta (meta_key, meta_value, updated_at)
VALUES ('schema_status', 'sql_migrated', NOW(6))
ON DUPLICATE KEY UPDATE meta_value = VALUES(meta_value), updated_at = VALUES(updated_at);

-- =============================================================================
-- 7. 清理临时存储过程与恢复会话设置
-- =============================================================================
DROP PROCEDURE IF EXISTS pp_add_column_if_missing;
DROP PROCEDURE IF EXISTS pp_add_index_if_missing;
DROP PROCEDURE IF EXISTS pp_add_unique_index_if_missing;

SET SQL_SAFE_UPDATES = @OLD_SQL_SAFE_UPDATES;

-- =============================================================================
-- 8. 升级后结构核对（失败 SIGNAL，避免静默半升级）
-- =============================================================================
SET @pp_missing := (
  SELECT COUNT(*) FROM (
    SELECT 'verification_records.document_type' AS col
    FROM DUAL WHERE NOT EXISTS (
      SELECT 1 FROM information_schema.COLUMNS
      WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'verification_records' AND COLUMN_NAME = 'document_type'
    )
    UNION ALL
    SELECT 'verification_records.document_key'
    FROM DUAL WHERE NOT EXISTS (
      SELECT 1 FROM information_schema.COLUMNS
      WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'verification_records' AND COLUMN_NAME = 'document_key'
    )
    UNION ALL
    SELECT 'batch_jobs.config_json'
    FROM DUAL WHERE NOT EXISTS (
      SELECT 1 FROM information_schema.COLUMNS
      WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'batch_jobs' AND COLUMN_NAME = 'config_json'
    )
    UNION ALL
    SELECT 'workbench_settings.llm_assist_json'
    FROM DUAL WHERE NOT EXISTS (
      SELECT 1 FROM information_schema.COLUMNS
      WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'workbench_settings' AND COLUMN_NAME = 'llm_assist_json'
    )
    UNION ALL
    SELECT 'pp_schema_meta'
    FROM DUAL WHERE NOT EXISTS (
      SELECT 1 FROM information_schema.TABLES
      WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'pp_schema_meta'
    )
  ) m
);

SET @pp_preflight_sql := IF(
  @pp_missing > 0,
  'SIGNAL SQLSTATE ''45000'' SET MESSAGE_TEXT = ''mysql-migration-v2 validation failed: required columns/tables missing.''',
  'SELECT 1'
);
PREPARE pp_preflight_stmt FROM @pp_preflight_sql;
EXECUTE pp_preflight_stmt;
DEALLOCATE PREPARE pp_preflight_stmt;

SELECT TABLE_NAME, COUNT(*) AS column_count
FROM information_schema.COLUMNS
WHERE TABLE_SCHEMA = DATABASE()
GROUP BY TABLE_NAME
ORDER BY TABLE_NAME;

SELECT meta_key, meta_value, updated_at
FROM pp_schema_meta
ORDER BY meta_key;
