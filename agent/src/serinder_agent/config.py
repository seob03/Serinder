"""Python Agent 실행 설정.

모델명, Java 백엔드 주소, timeout, CORS처럼 배포 환경마다 달라지는 값은
코드에 하드코딩하지 않고 ``.env`` 또는 환경 변수에서 읽는다. 비밀키도 같은
경로로 주입하며 이 모듈은 키를 로그나 그래프 상태에 복사하지 않는다.
"""

from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """런타임 설정 묶음.

    ``.env`` is intentionally read from both the Agent directory and the
    repository root so another developer can reuse the existing local file.
    """

    # Agent가 사용자 데이터의 원본으로 호출할 Java API 주소다.
    java_backend_url: str = "http://localhost:8080"
    backend_timeout_seconds: float = 10.0
    # API 키가 없으면 LLM 대신 deterministic fallback router를 사용한다.
    openai_api_key: str | None = None
    # Luna is the cost-sensitive model used for high-volume intent routing.
    # Override with OPENAI_AGENT_MODEL when a different model is needed.
    openai_agent_model: str = "gpt-5.6-luna"
    # 복합 계획만 별도 추론 예산으로 비교한다. 다른 역할 설정은 유지한다.
    openai_task_planner_reasoning_effort: Literal["none", "low", "medium", "high", "xhigh", "max"] = "none"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    # SQLite chat history path. Relative paths are resolved from the Agent dir.
    agent_chat_db_path: str = "data/agent-chat.sqlite3"

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def cors_origin_list(self) -> list[str]:
        """쉼표로 적은 CORS origin을 FastAPI middleware용 목록으로 변환한다."""

        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]
