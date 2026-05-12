"""Configuration module loading environment variables.

Uses ``pydantic.BaseSettings`` to read variables from the environment (or a
``.env`` file when ``python-dotenv`` is installed). This keeps secrets out of
source code.
"""

from __future__ import annotations

from pydantic import Field
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    # API key used by clients to authenticate requests
    API_KEY: str = Field(..., env="API_KEY")

    # Default Google API key for local testing (optional – the client may send its own)
    GOOGLE_API_KEY: str = Field("", env="GOOGLE_API_KEY")

    # Google Chat internal LLM — used by /chat/sync when client omits model/api_key
    GOOGLE_CHAT_LLM_MODEL: str = Field("openrouter", env="GOOGLE_CHAT_LLM_MODEL")
    GOOGLE_CHAT_LLM_API_KEY: str = Field("", env="GOOGLE_CHAT_LLM_API_KEY")

    # Rate‑limiting: maximum requests per minute per API key
    RATE_LIMIT_PER_MINUTE: int = Field(30, env="RATE_LIMIT_PER_MINUTE")

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"


settings = Settings()

__all__ = ["settings"]
