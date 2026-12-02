from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "Rivo Catalogue Engine"
    app_env: str = "development"
    app_host: str = "127.0.0.1"
    app_port: int = 8000
    log_level: str = "INFO"
    api_key: str | None = Field(default=None, validation_alias="RIVO_ENGINE_API_KEY")
    admin_api_key: str | None = Field(default=None, validation_alias="RIVO_ENGINE_ADMIN_KEY")
    vendor_api_key: str | None = Field(default=None, validation_alias="RIVO_ENGINE_VENDOR_KEY")
    customer_api_key: str | None = Field(default=None, validation_alias="RIVO_ENGINE_CUSTOMER_KEY")

    # Credentials stay server-side. Never expose the service-role key to clients.
    supabase_url: str | None = None
    supabase_anon_key: str | None = None
    supabase_service_role_key: str | None = None

    local_data_dir: str = "./data/runtime"
    max_image_upload_bytes: int = 12 * 1024 * 1024
    image_size: int = 1000
    image_source_allowed_hosts: str = ""
    image_source_timeout_seconds: float = 15.0
    serpapi_api_key: str | None = None
    master_image_bucket: str = "product-images"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
        populate_by_name=True,
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
