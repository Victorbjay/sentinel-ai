from pydantic_settings import BaseSettings, SettingsConfigDict
from typing import List, Optional


class Settings(BaseSettings):
    PROJECT_NAME: str = "Sently AI"
    VERSION: str = "0.3.0"
    API_V1_STR: str = "/api/v1"
    ENVIRONMENT: str = "development"
    DEBUG: bool = True

    # Database
    POSTGRES_SERVER: str = "localhost"
    POSTGRES_PORT: int = 5432
    POSTGRES_USER: str = "sentinel"
    POSTGRES_PASSWORD: str = "sentinel_secure_pass"
    POSTGRES_DB: str = "sentinel_db"
    DATABASE_URL: str = "postgresql+asyncpg://sentinel:sentinel_secure_pass@localhost:5432/sentinel_db"

    # Security
    SECRET_KEY: str = "sentinel_super_secret_dev_key_2026_elections"
    REVIEWER_API_KEY: str = "sentinel-observer-2026"
    # Optional per-reviewer RBAC tokens: "token1:lead_fact_checker:Amina,token2:field_observer:Chidi"
    # or JSON object {"token1": {"role": "lead_fact_checker", "name": "Amina"}}
    REVIEWER_TOKENS: str = ""
    RATE_LIMIT_DEFAULT: str = "60/minute"
    RATE_LIMIT_INGEST: str = "20/minute"
    ALLOWED_ORIGINS: List[str] = [
        "http://localhost:3000",
        "http://localhost:8000",
        "http://127.0.0.1:3000",
        "http://127.0.0.1:8000",
    ]

    # Vector & Embeddings — multilingual model for Nigerian languages (ha, yo, ig, pcm, en)
    EMBEDDING_MODEL_NAME: str = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    EMBEDDING_DIMENSION: int = 384
    EMBEDDING_THREADS: Optional[int] = None

    # Optional AI Keys (Azure OpenAI takes priority over Gemini when configured)
    AZURE_OPENAI_ENDPOINT: str = ""
    AZURE_OPENAI_API_KEY: str = ""
    AZURE_OPENAI_DEPLOYMENT: str = "gpt-4o-mini"
    AZURE_OPENAI_API_VERSION: str = "2024-10-21"
    OPENAI_API_KEY: str = ""
    GEMINI_API_KEY: str = ""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")


settings = Settings()
