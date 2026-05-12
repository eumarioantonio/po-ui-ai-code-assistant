"""LLM factory with provider abstraction and error classification.

``LLMFactory.build`` returns the correct LangChain chat model for the
requested provider. ``LLMFactory.classify_error`` maps raw provider exceptions
to user-friendly ``RuntimeError`` messages so the router can surface them
without leaking internal stack traces.
"""

from __future__ import annotations

import importlib
import logging
from typing import Dict, Tuple

from langchain_core.language_models.chat_models import BaseChatModel

logger = logging.getLogger(__name__)

# provider → (model_name, module_path, class_name, base_url | None)
_REGISTRY: Dict[str, Tuple[str, str, str, str | None]] = {
    "openai": ("gpt-4.1", "langchain_openai", "ChatOpenAI", None),
    "anthropic": ("claude-3-7-sonnet-20250219", "langchain_anthropic", "ChatAnthropic", None),
    "google": ("gemini-2.0-flash", "langchain_google_genai", "ChatGoogleGenerativeAI", None),
    "openrouter": ("google/gemini-2.0-flash-001", "langchain_openai", "ChatOpenAI", "https://openrouter.ai/api/v1"),
}

# Keywords that signal a 401-equivalent (invalid key) from any provider
_INVALID_KEY_SIGNALS = (
    "401",
    "API_KEY_INVALID",
    "invalid_api_key",
    "Invalid API key",
    "API key not valid",
    "authentication",
    "Unauthorized",
)

# Keywords that signal a 429-equivalent (quota / rate-limit)
_QUOTA_SIGNALS = (
    "429",
    "RESOURCE_EXHAUSTED",
    "quota",
    "rate_limit",
    "RateLimitError",
    "too many requests",
)


class LLMFactory:
    """Factory for instantiating LangChain LLM clients."""

    @staticmethod
    def build(model: str, api_key: str, model_name: str | None = None) -> BaseChatModel:
        """Instantiate the LangChain chat model for the given provider.

        Parameters
        ----------
        model:
            Provider identifier — one of ``"openai"``, ``"anthropic"``, ``"google"``, ``"openrouter"``.
        api_key:
            The API key supplied by the user for this provider.
        model_name:
            Optional override for the specific model. If ``None``, uses the
            default from ``_REGISTRY``.

        Raises
        ------
        ValueError
            If *model* is not registered.
        """
        if model not in _REGISTRY:
            raise ValueError(
                f"Unsupported model {model!r}. Expected one of {sorted(_REGISTRY)}."
            )

        default_model_name, module_path, class_name, base_url = _REGISTRY[model]
        resolved_name = model_name or default_model_name
        module = importlib.import_module(module_path)
        cls = getattr(module, class_name)

        kwargs: dict = {"model": resolved_name, "api_key": api_key, "temperature": 0.0}
        if base_url:
            kwargs["base_url"] = base_url

        logger.debug("LLMFactory.build provider=%s model=%s", model, resolved_name)
        return cls(**kwargs)

    @staticmethod
    def classify_error(exc: Exception) -> RuntimeError:
        """Map a raw provider exception to a user-friendly ``RuntimeError``.

        Recognises invalid-API-key (401) and quota-exhausted (429) patterns
        across OpenAI, Anthropic and Google error messages.

        Parameters
        ----------
        exc:
            The original exception raised by the LangChain provider.

        Returns
        -------
        RuntimeError
            A new exception with a clean, user-facing message. Returns the
            original *exc* wrapped in ``RuntimeError`` when no pattern matches.
        """
        msg = str(exc)

        if any(sig in msg for sig in _INVALID_KEY_SIGNALS):
            return RuntimeError(
                "API key inválida. Verifique a chave do provedor selecionado."
            )

        if any(sig in msg for sig in _QUOTA_SIGNALS):
            return RuntimeError(
                "Limite de quota da API atingido. Aguarde um momento e tente novamente."
            )

        return RuntimeError(str(exc))


__all__ = ["LLMFactory"]
