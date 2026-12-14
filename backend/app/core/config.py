import os
from pydantic_settings import BaseSettings, SettingsConfigDict

# Lakeview bootstrap data only. Authenticated gate requests use the admin record.
DEFAULT_SOCIETY_ID = "a1b2c3d4-e5f6-7890-abcd-111111111111"
DEFAULT_GEMINI_MODEL = "gemini-3.1-flash-lite"
GEMINI_FALLBACK_MODELS = ("gemini-3.5-flash-lite", "gemini-3.8-flash", "gemini-3.6-flash")

class Settings(BaseSettings):
    PROJECT_NAME: str = "Hamsayaa Backend Webhook Engine"
    API_V1_STR: str = "/api/v1"
    JWT_SECRET_KEY: str = "hamsayaa-jwt-secret-change-in-production-2026"
    
    # Meta WhatsApp API Secrets
    WHATSAPP_GRAPH_VERSION: str = "v23.0"
    WHATSAPP_APP_ID: str = ""
    WHATSAPP_APP_SECRET: str = ""
    WHATSAPP_ACCESS_TOKEN: str = ""
    WHATSAPP_TEST_NUMBER: str = ""
    WHATSAPP_PHONE_NUMBER_ID: str = "1229806946879920"
    WHATSAPP_VERIFY_TOKEN: str = "hamsayaa_webhook_verify_token_secure"
    
    # Gemini API Engine
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = DEFAULT_GEMINI_MODEL

    # Database Connection
    SUPABASE_URL: str = ""
    SUPABASE_PUBLISHABLE_KEY: str = ""
    SUPABASE_SECRET_KEY: str = ""
    SUPABASE_JWKS_URL: str = ""
    
    # Background Jobs (Redis / Celery)
    UPSTASH_REDIS_REST_URL: str = ""
    UPSTASH_REDIS_REST_TOKEN: str = ""
    REDIS_URL: str = "redis://localhost:6379/0"
    
    # Per-society Defaults
    SOCIETY_PAYMENT_ACCOUNT_DETAILS: str = ""
    
    # Observability
    SENTRY_DSN: str = ""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )

    @property
    def gemini_model_candidates(self) -> list[str]:
        configured = self.GEMINI_MODEL.strip().removeprefix("models/")
        candidates = [DEFAULT_GEMINI_MODEL, *GEMINI_FALLBACK_MODELS]
        if configured and not configured.startswith("gemini-2.") and configured not in {
            "gemini-3.7-flash", "gemini-flash-latest", "gemini-3-flash-preview",
        }:
            candidates.append(configured)
        return list(dict.fromkeys(candidates))

settings = Settings()
