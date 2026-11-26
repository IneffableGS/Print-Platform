from pathlib import Path

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

_REPO_ROOT = Path(__file__).resolve().parents[3]
_DEFAULT_DB = (_REPO_ROOT / ".data" / "print_platform.db").as_posix()


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore")

    # 默认嵌入式 SQLite，无需安装或启动独立数据库。
    database_url: str = f"sqlite+pysqlite:///{_DEFAULT_DB}"
    service_name: str = "policy-print-diff-workbench"
    service_version: str = "1.0.0"
    database_connect_timeout_seconds: int = 3
    # 构建后的前端目录。存在时由 API 进程直接托管页面。
    static_dir: str = str(_REPO_ROOT / "dist")
    # 双版本 PDF 比对的本地文件目录。任务与结果仍写入主库。
    pdf_compare_dir: str = str(_REPO_ROOT / ".data" / "pdf-compare")
    # 缺陷局部截图独立固化目录（严禁纳入 TTL 自动清理）
    evidence_dir: str = str(_REPO_ROOT / ".data" / "evidence")
    bootstrap_admin_username: str = "17018690"
    bootstrap_admin_password: str = "123"
    host: str = "127.0.0.1"
    port: int = 8001

    # S3（兼容 AWS / MinIO）
    s3_endpoint_url: str = ""
    s3_region: str = "cn-north-1"
    s3_access_key_id: str = ""
    s3_secret_access_key: str = ""
    s3_bucket: str = ""
    s3_prefix: str = "print-verify/"
    s3_force_path_style: bool = True
    # 新合同在青云对象存储根前缀（支持 pdf/ 扁平、按日或按小时子目录）。
    s3_new_pdf_root: str = "pdf/"
    # 旧合同青云前缀（双端对象存储模式；可通过环境变量 OLD_S3_PREFIX 覆盖）。
    s3_old_pdf_root: str = "pdf/old/"
    old_s3_prefix: str = Field(
        default="",
        validation_alias=AliasChoices("OLD_S3_PREFIX", "old_s3_prefix"),
    )

    @property
    def resolved_old_s3_root(self) -> str:
        return (self.old_s3_prefix or self.s3_old_pdf_root or "pdf/old/").strip()
    # 旧合同本地投递目录（Linux 常用 /tmp/pdf；处理完移入 done/ 或 failed/）。
    old_contract_dir: str = "/tmp/pdf"

    # Batch verification
    batch_schedule_enabled: bool = False
    batch_cron: str = "0 8 * * *"
    batch_timezone: str = "Asia/Shanghai"
    batch_concurrency: int = 2
    batch_tmp_dir: str = ""
    batch_item_stale_minutes: int = 120
    # 批量终验默认关注字段（逗号分隔 fieldKey）；空则用内置核心清单
    batch_core_fields: str = ""
    # 可选管理员写操作口令（留空时不启用拦截）
    admin_access_token: str = ""
    # 本地敏感保单 PDF 保留天数（0 表示关闭自动清理）
    file_retention_days: int = 7
