from functools import lru_cache

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "AI Data Pipeline Generator API"
    app_env: str = Field(default="development", alias="ENV")
    app_host: str = "0.0.0.0"
    app_port: int = 8000
    app_log_level: str = "INFO"
    app_log_json: bool = True
    app_trust_proxy_headers: bool = False

    api_v1_prefix: str = "/api/v1"

    database_url: str = "postgresql+psycopg://postgres:postgres@localhost:5432/aidpg"
    jwt_secret_key: str = "replace-this-with-at-least-32-characters-secret"
    jwt_algorithm: str = "HS256"
    jwt_access_token_ttl_minutes: int = 30
    cors_origins: list[str] = ["http://localhost:3000"]
    default_secret_backend: str = "db_encrypted"
    # Fernet key for local encrypted DB secret storage.
    secret_encryption_key: str = "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY="
    csv_upload_dir: str = "./data/uploads"
    csv_max_upload_bytes: int = 10 * 1024 * 1024
    csv_profile_max_distinct_scan_rows: int = 50000
    artifact_storage_dir: str = "./data/artifacts"
    redis_url: str = "redis://localhost:6379/0"
    celery_broker_url: str = "redis://localhost:6379/0"
    celery_result_backend: str = "redis://localhost:6379/1"
    celery_task_always_eager: bool = False
    rate_limit_enabled: bool = False
    rate_limit_requests: int = 120
    rate_limit_window_seconds: int = 60
    rate_limit_exempt_paths: list[str] = ["/api/v1/health", "/docs", "/openapi.json"]
    secure_headers_hsts_enabled: bool = False
    demo_mode: bool = False
    demo_seed_on_startup: bool = True
    demo_tenant_name: str = "Acme Retail Group"
    demo_workspace_name: str = "Executive Demo Workspace"
    demo_workspace_slug: str = "executive-demo"
    demo_admin_email: str = "demo-admin@aidpg.local"
    demo_admin_password: str = "DemoPass123!"
    demo_admin_name: str = "Demo Admin"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    @field_validator("jwt_secret_key")
    @classmethod
    def validate_jwt_secret_key(cls, value: str) -> str:
        if len(value) < 32:
            msg = "jwt_secret_key must be at least 32 characters"
            raise ValueError(msg)
        return value


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
