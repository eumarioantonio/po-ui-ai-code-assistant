import pytest
from fastapi.testclient import TestClient
from unittest.mock import MagicMock, patch
from app.main import app
from app.config import settings

client = TestClient(app)

def test_verify_api_key_invalid():
    response = client.post(
        "/chat",
        headers={"X-API-Key": "wrong-key"},
        json={"message": "hello", "model": "openai", "api_key": "user-llm-key"}
    )
    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid API key"

def test_chat_endpoint_validation_error():
    # Model invalido
    response = client.post(
        "/chat",
        headers={"X-API-Key": settings.API_KEY},
        json={"message": "hello", "model": "invalid-model", "api_key": "user-llm-key"}
    )
    assert response.status_code == 422

@patch("app.services.chatbot._run_graph")
def test_chat_endpoint_success(mock_run_graph):
    mock_run_graph.return_value = "Mocked LLM Response"
    
    # Simula chamada SSE
    response = client.post(
        "/chat",
        headers={"X-API-Key": settings.API_KEY},
        json={"message": "Olá", "model": "openai", "api_key": "user-llm-key"}
    )
    
    assert response.status_code == 200
    assert response.headers["content-type"] == "text/event-stream; charset=utf-8"
    
    # Verifica o formato SSE: data: {"answer": "..."}\n\n
    content = response.text
    assert "data: " in content
    assert "Mocked LLM Response" in content
