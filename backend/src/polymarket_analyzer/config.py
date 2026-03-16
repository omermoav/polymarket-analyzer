"""Application configuration via environment variables."""

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """All configuration loaded from environment variables."""

    # API Keys
    tavily_api_key: str
    openai_api_key: str

    # MongoDB
    mongodb_uri: str = "mongodb://localhost:27017"
    mongodb_database: str = "polymarket_analyzer"

    # OpenAI
    openai_model: str = "gpt-4o-mini"
    judge_model: str = "gpt-4.1-mini"  # More capable model for LLM judge comparison

    # Auth
    jwt_secret: str = "change-me-in-production"

    # Server
    host: str = "0.0.0.0"
    port: int = 8000
    cors_origins: list[str] = ["http://localhost:5173", "http://localhost:3000"]

    # Pipeline defaults
    max_articles: int = 15
    max_deep_sources: int = 15
    tavily_timeout: float = 60.0
    min_relevance_score: float = 0.35

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8"}


_settings: Settings | None = None


def get_settings() -> Settings:
    """Get cached settings instance."""
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings
