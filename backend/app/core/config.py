from pathlib import Path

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
    bootstrap_admin_username: str = "reviewer"
    bootstrap_admin_password: str = "reviewer-local"
    host: str = "127.0.0.1"
    port: int = 8001
