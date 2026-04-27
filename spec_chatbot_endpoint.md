# Spec: Chatbot API Endpoint for PO UI Platform

## Objective
Create a new backend API endpoint in Python using **LangChain/LangGraph** that will serve as the communication bridge between the PO UI front‑end and a Large Language Model (LLM). The endpoint must accept a JSON payload containing a user message, forward the message to the configured LLM, and return the LLM's response in a JSON structure. This will enable a chatbot feature inside PO UI applications.

**User stories**
1. *Como usuário da aplicação PO UI, quero digitar uma mensagem e receber uma resposta do bot em tempo real.*
2. *Como desenvolvedor, preciso de um endpoint simples, seguro e testável que encapsule a lógica de chamada ao LLM.*
3. *Como administrador, quero poder trocar a LLM (por exemplo, OpenAI, Anthropic) apenas alterando a configuração, sem mudar código.*

## Tech Stack
- **Python 3.11**
- **FastAPI** – lightweight async web framework
- **LangGraph** – orchestration library for LLM workflows
- **Pydantic** – request/response validation
- **Uvicorn** – ASGI server for development
- **Poetry** – dependency management (optional)
- **pytest** – unit testing
- **httpx** – for integration tests

## Commands
```bash
# Install dependencies
poetry install   # or: pip install -r requirements.txt

# Run the development server
uvicorn app.main:app --reload --port 8000

# Run tests with coverage
pytest -q --cov=app

# Lint/format
ruff check .
ruff format .
```

## Project Structure
```
app/
├─ __init__.py
├─ main.py                # FastAPI app instance and route registration
├─ router.py              # API router with the /chat endpoint
├─ schemas.py             # Pydantic models for request/response
├─ services/
│   ├─ __init__.py
│   └─ chatbot.py         # LangGraph workflow that calls the LLM
└─ config.py              # Settings (LLM provider, API keys, etc.)

tests/
├─ __init__.py
├─ conftest.py            # fixtures for test client & mock LLM
└─ test_chat_endpoint.py # unit/integration tests for the endpoint
```

## Code Style
- Follow **PEP 8** and **ruff** formatting rules.
- Use **type hints** everywhere; `from __future__ import annotations` is enabled.
- Keep functions **pure** when possible; side‑effects (LLM calls) are isolated in `services/chatbot.py`.
- All public objects are exported via `__all__` for clarity.

**Example snippet (router.py)**
```python
from fastapi import APIRouter, Depends
from app.schemas import ChatRequest, ChatResponse
from app.services.chatbot import get_chatbot_response

router = APIRouter()

@router.post("/chat", response_model=ChatResponse)
async def chat(request: ChatRequest, response: ChatResponse = Depends(get_chatbot_response)):
    """Receive a user message and return the LLM answer.

    The heavy lifting is delegated to ``get_chatbot_response`` which
    executes the LangGraph graph. Errors are transformed into HTTP 400/500
    with clear messages.
    """
    return response
```

## Testing Strategy
- **Unit tests** for pure functions in `services/chatbot.py` using `pytest` and `unittest.mock` to stub the LLM client.
- **Integration tests** for the FastAPI route using `httpx.AsyncClient` against the app instance.
- Aim for **≥ 90 % coverage** on the `app/` package.
- CI pipeline must run `pytest --cov=app` and fail on coverage < 90.

- ## Boundaries
### Always do
- Validate incoming payloads with Pydantic models.
- Log the user message (without persisting personal data) and the LLM response for observability.
- Return HTTP 200 with `{ "answer": "..." }` on success.
- Raise HTTP 400 for malformed requests, HTTP 500 for internal errors.

### Ask first
- Changing the LLM provider or model version.
- Modifying the response schema (e.g., adding metadata).
*Authentication/authorization is now required: the endpoint will be protected by an API key.*
*Streaming responses are enabled; any change to streaming behavior must be reviewed.*
*Rate‑limiting configuration (requests per minute per client) is fixed; changes require approval.*

- ### Never do
- Store raw user messages or LLM responses in a database without consent.
- Expose internal exception traces to the client.
- Hard‑code API keys; they must come from environment variables or secret manager.

## Success Criteria
- **Functional**: POST `/chat` with `{ "message": "Olá" }` returns `{ "answer": "..." }` within 2 seconds.
- **Performance**: 95 % of requests complete < 1.5 s under load of 50 RPS.
- **Reliability**: Unit + integration test suite passes on CI; coverage ≥ 90 %.
- **Security**: No secret appears in source code; all external calls are over HTTPS.
## Decisions (resolved)
1. **Proteção:** O endpoint continuará protegido por **API key** (cabeçalho `X-API-Key`).
2. **Provedor LLM:** O cliente pode escolher entre **OpenAI gpt‑4o**, **Anthropic claude‑3** ou **Google Gemini**. O modelo e a respectiva `API_KEY` são enviados pelo front‑end em um modal (campo `model` e `api_key`).
3. **Streaming:** As respostas são enviadas em **streaming** via Server‑Sent Events (SSE).
4. **Rate‑limiting:** Mantém‑se **30 requisições por minuto** por API key, configurado com `slowapi`.
4. Is there a need for rate‑limiting per client?

---
*Spec created on 2026‑04‑15.*
