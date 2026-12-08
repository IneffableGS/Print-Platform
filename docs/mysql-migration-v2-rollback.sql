-- ============================================================================
-- Print-Platform MySQL 8.0+ 增量迁移回滚脚本（v2 -> v1）
-- ============================================================================
-- 说明：
--   1. 仅用于回滚 docs/mysql-migration-v2.sql 新增的列与索引；不会删除核心业务表。
--   2. 若需完整还原回升级前的数据状态，建议优先使用 mysqldump 物理备份恢复。
--   3. 全脚本幂等，可安全重复执行。
--
-- 执行方式：
--   mysql -h 127.0.0.1 -P 3306 -u root -p print_platform < docs/mysql-migration-v2-rollback.sql
-- ============================================================================

USE print_platform;

SET NAMES utf8mb4;

DROP PROCEDURE IF EXISTS pp_drop_index_if_exists;
DROP PROCEDURE IF EXISTS pp_drop_column_if_exists;

DELIMITER $$

CREATE PROCEDURE pp_drop_index_if_exists(
  IN p_table VARCHAR(64),
  IN p_index VARCHAR(64)
)
BEGIN
  DECLARE v_exists INT DEFAULT 0;
  SELECT COUNT(*) INTO v_exists
  FROM information_schema.STATISTICS
  WHERE TABLE_SCHEMA = DATABASE()
    AND TABLE_NAME = p_table
    AND INDEX_NAME = p_index;

  IF v_exists > 0 THEN
    SET @ddl = CONCAT('DROP INDEX `', p_index, '` ON `', p_table, '`');
    PREPARE stmt FROM @ddl;
    EXECUTE stmt;
    DEALLOCATE PREPARE stmt;
  END IF;
END$$

CREATE PROCEDURE pp_drop_column_if_exists(
  IN p_table VARCHAR(64),
  IN p_column VARCHAR(64)
)
BEGIN
  DECLARE v_exists INT DEFAULT 0;
  SELECT COUNT(*) INTO v_exists
  FROM information_schema.COLUMNS
  WHERE TABLE_SCHEMA = DATABASE()
    AND TABLE_NAME = p_table
    AND COLUMN_NAME = p_column;

  IF v_exists > 0 THEN
    SET @ddl = CONCAT('ALTER TABLE `', p_table, '` DROP COLUMN `', p_column, '`');
    PREPARE stmt FROM @ddl;
    EXECUTE stmt;
    DEALLOCATE PREPARE stmt;
  END IF;
END$$

DELIMITER ;

-- 1. 回滚 verification_records 新增索引与列（Track B1）
CALL pp_drop_index_if_exists('verification_records', 'ix_verification_records_document_type');
CALL pp_drop_index_if_exists('verification_records', 'ix_verification_records_document_key');
CALL pp_drop_column_if_exists('verification_records', 'document_key');
CALL pp_drop_column_if_exists('verification_records', 'document_type');

-- 2. 回滚 workbench_settings 新增列（Track B2/B3 + 间隔调度）
CALL pp_drop_column_if_exists('workbench_settings', 'schedule_interval_minutes');
CALL pp_drop_column_if_exists('workbench_settings', 'llm_assist_json');

-- 3. 回滚 batch_job_items 新增列与索引（0f1d647 + QingCloud/MySQL/Oracle 管道）
CALL pp_drop_index_if_exists('batch_job_items', 'ix_batch_job_items_qc_identity');
CALL pp_drop_column_if_exists('batch_job_items', 'qingcloud_reused');
CALL pp_drop_column_if_exists('batch_job_items', 'qingcloud_local_path');
CALL pp_drop_column_if_exists('batch_job_items', 'qingcloud_object_identity');
CALL pp_drop_column_if_exists('batch_job_items', 'download_http_status');
CALL pp_drop_column_if_exists('batch_job_items', 'download_attempts');
CALL pp_drop_column_if_exists('batch_job_items', 'oracle_match_count');
CALL pp_drop_column_if_exists('batch_job_items', 'new_pdf_local_path');
CALL pp_drop_column_if_exists('batch_job_items', 'new_pdf_url');
CALL pp_drop_column_if_exists('batch_job_items', 'new_source_kind');
-- 注意：source_fingerprint 在升级前的基线库中可能已存在且有数据，回滚不删除该列。

-- 4. 恢复 batch_jobs.rules_version 默认值至 batch-audit-1（不改已有记录）
ALTER TABLE batch_jobs
  MODIFY COLUMN rules_version VARCHAR(64) NOT NULL DEFAULT 'batch-audit-1';

DROP PROCEDURE IF EXISTS pp_drop_index_if_exists;
DROP PROCEDURE IF EXISTS pp_drop_column_if_exists;
