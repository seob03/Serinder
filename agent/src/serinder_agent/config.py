"""Environment-backed configuration for the Python Agent service."""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime settings.

    ``.env`` is intentionally read from both the Agent directory and the
    repository root so another developer can reuse the existing local file.
    """

    java_backend_url: str = "http://localhost:8080"
    backend_timeout_seconds: float = 10.0
    openai_api_key: str | None = None
    openai_chat_model: str = "gpt-4o-mini"
    # Luna is the cost-sensitive model used for high-volume intent routing.
    # Override with OPENAI_AGENT_MODEL when a different model is needed.
    openai_agent_model: str = "gpt-5.6-luna"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def cors_origin_list(self) -> list[str]:
        """Return comma-separated origins in the form FastAPI expects."""

        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]
