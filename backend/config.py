"""Runtime configuration. Values come from the environment or backend/.env."""

from __future__ import annotations

from functools import lru_cache

from dotenv import load_dotenv
from pydantic_settings import BaseSettings, SettingsConfigDict

# Export backend/.env into os.environ so boto3 picks up AWS_ACCESS_KEY_ID etc.
# locally; real deployment env vars win (override=False).
load_dotenv(override=False)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "Andaaz Se API"
    version: str = "0.1.0"

    aws_region: str = "us-east-1"
    s3_bucket: str = "andaaz-se-media"
    bedrock_model_id: str = "us.amazon.nova-pro-v1:0"
    nova_api_key: str = ""
    nova_model_id: str = "nova-pro-v1"

    frontend_origins: str = "http://localhost:3000,https://main.d28s4aktp3n7b5.amplifyapp.com"
    max_upload_mb: int = 100
    presign_expires_seconds: int = 900
    job_timeout_seconds: int = 600
    use_stubs: bool = True
    stub_stage_delay_seconds: float = 1.0

    @property
    def cors_origins(self) -> list[str]:
        return [origin.strip() for origin in self.frontend_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
