"""Tests for the POST /chat/sync endpoint (GoogleChatRequest)."""

from __future__ import annotations

from unittest.mock import patch

from fastapi.testclient import TestClient

from app.config import settings
from app.main import app

client = TestClient(app)

HEADERS = {"X-API-Key": settings.API_KEY}


@patch("app.services.chatbot._run_graph")
@patch("app.config.settings.GOOGLE_CHAT_LLM_API_KEY", "test-internal-key")
def test_sync_minimal_payload_uses_env_defaults(mock_run_graph):
    """Only message provided — model defaults to GOOGLE_CHAT_LLM_MODEL, api_key from GOOGLE_CHAT_LLM_API_KEY."""
    mock_run_graph.return_value = "resposta do LLM"

    response = client.post(
        "/chat/sync",
        headers=HEADERS,
        json={"message": "Olá"},
    )

    assert response.status_code == 200
    data = response.json()
    assert data["answer"] == "resposta do LLM"

    # Verify the ChatRequest built by _resolve_llm_config used the correct defaults
    call_args = mock_run_graph.call_args[0][0]
    assert call_args.model == settings.GOOGLE_CHAT_LLM_MODEL
    assert call_args.api_key == "test-internal-key"


@patch("app.services.chatbot._run_graph")
def test_sync_full_payload(mock_run_graph):
    """All fields provided — no fallback needed."""
    mock_run_graph.return_value = "full response"

    response = client.post(
        "/chat/sync",
        headers=HEADERS,
        json={
            "message": "Explique po-table",
            "model": "openai",
            "api_key": "sk-user-key",
            "thread_id": "abc-123",
            "channel": "customer_support",
        },
    )

    assert response.status_code == 200
    assert response.json()["answer"] == "full response"

    call_args = mock_run_graph.call_args[0][0]
    assert call_args.model == "openai"
    assert call_args.api_key == "sk-user-key"
    assert call_args.thread_id == "abc-123"
    assert call_args.channel == "customer_support"


@patch("app.config.settings.GOOGLE_CHAT_LLM_API_KEY", "")
def test_sync_no_api_key_and_no_env_returns_422():
    """api_key absent in payload AND env var empty → 422."""
    response = client.post(
        "/chat/sync",
        headers=HEADERS,
        json={"message": "Olá"},
    )

    assert response.status_code == 422
    assert "GOOGLE_CHAT_LLM_API_KEY" in response.json()["detail"]


def test_sync_invalid_server_api_key_returns_401():
    """Wrong X-API-Key header → 401."""
    response = client.post(
        "/chat/sync",
        headers={"X-API-Key": "wrong-key"},
        json={"message": "Olá"},
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid API key"


@patch("app.services.chatbot._run_graph")
def test_sync_invalid_model_is_caught_by_chatrequest_validator(mock_run_graph):
    """Explicit invalid model → 422 from ChatRequest validator."""
    response = client.post(
        "/chat/sync",
        headers=HEADERS,
        json={"message": "Olá", "model": "invalid-provider"},
    )

    assert response.status_code == 422
    mock_run_graph.assert_not_called()
