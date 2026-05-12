"""FastAPI application entry point.

The module creates the :class:`fastapi.FastAPI` instance, registers the
``/chat`` router and configures the *slowapi* rate‑limiting middleware. The
application can be started with ``uvicorn app.main:app --reload``.
"""

from __future__ import annotations

import logging

try:
    import truststore

    truststore.inject_into_ssl()
except ImportError:
    pass  # truststore is optional — only needed behind corporate proxies

from fastapi import FastAPI
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address

from app.router import router

# Initialise the limiter – the same configuration is used in ``router.py``.
limiter = Limiter(key_func=get_remote_address)

logger = logging.getLogger(__name__)


def create_app() -> FastAPI:
    """Factory function that builds the FastAPI application.

    Using a factory makes the app easier to test (the test suite can import the
    function and obtain a fresh instance). All global configuration – rate
    limiting, exception handling and router registration – is performed here.
    """
    app = FastAPI(title="Chatbot API", version="0.1.0")

    # Attach the limiter to the app state so that the ``@limiter.limit``
    # decorator works inside the router.
    app.state.limiter = limiter

    # Register the default handler for ``RateLimitExceeded`` exceptions.
    # ``slowapi`` provides an ``exception_handler`` method on the limiter
    # instance that returns a callable compatible with FastAPI's exception
    # handling system.
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)  # type: ignore[arg-type]

    # Include the API router.
    app.include_router(router)

    # Warn if the internal LLM key for /chat/sync is not configured.
    from app.config import settings

    if not settings.GOOGLE_CHAT_LLM_API_KEY:
        logger.warning(
            "GOOGLE_CHAT_LLM_API_KEY não configurada. "
            "O endpoint /chat/sync operará sem chave de API interna."
        )

    return app


# The concrete ``app`` object used by ``uvicorn``.
app = create_app()

__all__ = ["app", "create_app"]
