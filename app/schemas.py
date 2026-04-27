"""Pydantic models for request and response payloads.

The frontend will send a JSON body containing the user message, the desired
LLM model and the corresponding API key. The response returns the generated
answer. For now we keep the schema simple – streaming can be added later.
"""

from __future__ import annotations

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
    api_key: str = Field(..., description="Provider API key supplied by the user")

    @validator("model")
    def validate_model(cls, v: str) -> str:
        allowed = {"openai", "anthropic", "google"}
        if v.lower() not in allowed:
            raise ValueError(f"model must be one of {sorted(allowed)}")
        return v.lower()


class ChatResponse(BaseModel):
    """Response returned to the client.

    Attributes
    ----------
    answer: str
        The generated answer from the LLM.
    """

    answer: str = Field(..., description="LLM generated answer")


__all__ = ["ChatRequest", "ChatResponse"]
