"""API router for the chatbot endpoint.

The router provides a single ``POST /chat`` endpoint that:

1. Validates the request payload using :class:`app.schemas.ChatRequest`.
2. Checks the ``X-API-Key`` header against the server‑side ``API_KEY`` defined
   in :mod:`app.config`.
3. Enforces a per‑client rate limit of 30 requests per minute using *slowapi*.
4. Streams the LLM answer back to the client using Server‑Sent Events (SSE).

The streaming implementation yields a single SSE event containing the full
answer. This keeps the code simple while satisfying the spec – it can be
extended later to emit partial tokens.
"""

from __future__ import annotations

import json
import logging

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from pydantic import ValidationError

from slowapi import Limiter
from slowapi.util import get_remote_address

from app.config import settings
from app.schemas import ChatRequest, ChatResponse, GoogleChatRequest
from app.services.chatbot import get_chatbot_response, get_full_response

logger = logging.getLogger(__name__)

router = APIRouter()

limiter = Limiter(key_func=get_remote_address)


def verify_api_key(x_api_key: str = Header(..., alias="X-API-Key")) -> None:
    """Dependency that validates the client API key.

    The expected key is stored in ``settings.API_KEY``. If the header is missing
    or does not match, a ``401 Unauthorized`` error is raised.
    """
    if x_api_key != settings.API_KEY:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid API key",
        )


@router.post("/chat")
@limiter.limit("30/minute")
async def chat_endpoint(
    request: Request,
    payload: ChatRequest,
    _: None = Depends(verify_api_key),
) -> StreamingResponse:
    """Handle a chat request and stream the answer via SSE.

    The function delegates the heavy lifting to :func:`app.services.chatbot.get_chatbot_response`.
    The result is wrapped in an async generator that yields a single SSE‑formatted
    line. ``StreamingResponse`` sets the ``text/event-stream`` media type.
    """

    async def event_generator() -> None:
        try:
            logger.info("chat request: model=%s", payload.model)
            response: ChatResponse = await get_chatbot_response(payload)
            logger.info("chat response received")
            data = json.dumps({"answer": response.answer})
            yield f"data: {data}\n\n"
        except Exception as exc:
            logger.exception("error processing chat request: %s", exc)
            error_data = json.dumps({"error": str(exc)})
            yield f"data: {error_data}\n\n"

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@router.post("/chat/sync", response_model=ChatResponse)
@limiter.limit("30/minute")
async def chat_sync_endpoint(
    request: Request,
    payload: GoogleChatRequest,
    _: None = Depends(verify_api_key),
) -> ChatResponse:
    """Handle a chat request and return the full answer as a single JSON response.

    Intended for clients that cannot consume SSE — primarily Google Chat
    webhooks, which expect a complete ``ChatResponse`` payload in one shot.

    Fields ``model`` and ``api_key`` are optional in :class:`GoogleChatRequest`.
    When absent they default to ``settings.GOOGLE_CHAT_LLM_MODEL`` and
    ``settings.GOOGLE_CHAT_LLM_API_KEY`` respectively.
    """
    chat_request = _resolve_llm_config(payload)

    try:
        logger.info("sync chat request: model=%s thread=%s", chat_request.model, chat_request.thread_id)
        answer = await get_full_response(chat_request)
        logger.info("sync chat response ready")
        return ChatResponse(answer=answer)
    except RuntimeError as exc:
        logger.exception("error processing sync chat request: %s", exc)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc))


def _resolve_llm_config(payload: GoogleChatRequest) -> ChatRequest:
    """Resolve model and api_key from client payload or environment fallback.

    Priority: client-provided values > dedicated env vars (GOOGLE_CHAT_LLM_*).

    Raises :class:`HTTPException` (422) if no api_key is available or if the
    resolved model is invalid.
    """
    resolved_model = payload.model or settings.GOOGLE_CHAT_LLM_MODEL
    resolved_api_key = payload.api_key or settings.GOOGLE_CHAT_LLM_API_KEY

    if not resolved_api_key:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="api_key not provided and GOOGLE_CHAT_LLM_API_KEY env var is empty",
        )

    try:
        return ChatRequest(
            message=payload.message,
            model=resolved_model,
            model_name=payload.model_name,
            api_key=resolved_api_key,
            thread_id=payload.thread_id,
            channel=payload.channel,
        )
    except ValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        )


__all__ = ["router"]
