-- ============================================================================
-- Print-Platform MySQL 增量升级回滚说明（v2）
-- 目标库：ppf（存量库；禁止删列式回滚）
-- ============================================================================
-- 安全策略（强制）：
--   1. 禁止 DROP COLUMN / DROP INDEX「逻辑回滚」——可能已有业务数据，删列不可逆。
--   2. 唯一正式回滚：用升级前对 ppf 的 mysqldump 全量恢复。
--   3. 本文件不执行任何破坏性 DDL，仅输出指引。
--
-- 升级前备份：
--   mysqldump --single-transaction --routines --triggers -u root -p ppf > backup_before_v2.sql
--
-- 回滚恢复：
--   mysql -u root -p -e "DROP DATABASE IF EXISTS ppf; CREATE DATABASE ppf DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;"
--   mysql -u root -p ppf < backup_before_v2.sql
--
-- DBeaver：不要对本文件做删列；只按上方用备份恢复。
-- ============================================================================

USE ppf;

SET NAMES utf8mb4;

SELECT
  'ROLLBACK_BLOCKED' AS status,
  'ppf rollback = restore mysqldump only; DROP COLUMN disabled' AS message,
  DATABASE() AS current_database,
  NOW(6) AS checked_at;
