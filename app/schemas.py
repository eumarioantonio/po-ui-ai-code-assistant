"""Pydantic models for request and response payloads.

The frontend will send a JSON body containing the user message, the desired
LLM model and the corresponding API key. The response returns the generated
answer. For now we keep the schema simple – streaming can be added later.
"""

from __future__ import annotations

from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, Field, validator


class ChatRequest(BaseModel):
    """Payload sent by the client.

    Attributes
    ----------
    message: str
        The user message that will be forwarded to the LLM.
    model: str
        Identifier of the LLM provider. Expected values are ``openai``,
        ``anthropic`` or ``google`` (matching the three main LLMs).
    api_key: str
        The API key for the selected provider. It is supplied by the user via
        the modal and **must not** be persisted on the server.
    """

    message: str = Field(..., min_length=1, description="User message")
    model: str = Field(..., description="LLM provider identifier")
    model_name: str | None = Field(
        default=None,
        description="Specific model name (e.g. 'claude-sonnet-4-20250514'). If omitted, uses provider default.",
    )
    api_key: str = Field(..., description="Provider API key supplied by the user")
    thread_id: str = Field(
        default_factory=lambda: str(uuid4()),
        description="Conversation thread ID — reuse the same ID to continue a multi-turn chat",
    )
    channel: Literal["dev_assistant", "customer_support"] = Field(
        default="dev_assistant",
        description="Delivery channel: 'dev_assistant' (Angular devs) or 'customer_support' (end-users)",
    )

    @validator("model")
    def validate_model(cls, v: str) -> str:
        allowed = {"openai", "anthropic", "google", "openrouter"}
        if v.lower() not in allowed:
            raise ValueError(f"model must be one of {sorted(allowed)}")
        return v.lower()


class GoogleChatRequest(BaseModel):
    """Payload para o endpoint /chat/sync (Google Chat).

    Os campos ``model`` e ``api_key`` são opcionais. Se ausentes,
    o router resolve a partir das variáveis de ambiente.
    """

    message: str = Field(..., min_length=1, description="Mensagem do usuário")
    model: str | None = Field(
        default=None,
        description="Provedor LLM (opcional — usa env se ausente)",
    )
    model_name: str | None = Field(
        default=None,
        description="Nome específico do modelo (opcional — usa default do provedor se ausente)",
    )
    api_key: str | None = Field(
        default=None,
        description="Chave de API do provedor (opcional — usa env se ausente)",
    )
    thread_id: str = Field(
        default_factory=lambda: str(uuid4()),
        description="ID da thread de conversa",
    )
    channel: Literal["dev_assistant", "customer_support"] = Field(
        default="dev_assistant",
        description="Canal de entrega",
    )


class ChatResponse(BaseModel):
    """Response returned to the client.

    Attributes
    ----------
    answer: str
        The generated answer from the LLM.
    """

    answer: str = Field(..., description="LLM generated answer")


__all__ = ["ChatRequest", "ChatResponse", "GoogleChatRequest"]
