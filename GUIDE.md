# Guia Técnico — PO UI AI Code Assistant (Backend)

> Leitura estimada: 20 min  
> Nível: Iniciante em Python/LangGraph

---

## 1. Visão Geral

Este repositório é o **backend** do assistente de IA do PO UI. Ele recebe uma mensagem do cliente, executa um agente LangGraph com memória de conversa que busca documentação PO UI e consulta um LLM, e retorna a resposta via SSE (streaming) ou JSON simples dependendo do canal.

```
Frontend Angular (SSE)           Google Chat Webhook (JSON)
       │                                   │
       │  POST /chat                       │  POST /chat/sync
       │  Header: X-API-Key                │  Header: X-API-Key
       │  Body: { message, model,          │  Body: { message }  ← model/api_key opcionais
       │    api_key, thread_id, channel }  │    (fallback: env vars GOOGLE_CHAT_LLM_*)
       ▼                                   ▼
┌──────────────────────────────────────────────────────────┐
│                 FastAPI  (app/main.py)                   │
│  ┌───────────────────────────────────────────────────┐   │
│  │             Router  (app/router.py)               │   │
│  │  • verifica X-API-Key    • rate limit 30 req/min  │   │
│  │  • /chat → StreamingResponse (SSE)                │   │
│  │  • /chat/sync → _resolve_llm_config() → JSON     │   │
│  └────────────────────┬──────────────────────────────┘   │
│                       │                                  │
│  ┌────────────────────▼──────────────────────────────┐   │
│  │          Chatbot  (services/chatbot.py)           │   │
│  │                                                   │   │
│  │  LLMFactory → LLM correto (OpenAI/Anthropic/Goog) │   │
│  │  MemorySaver → histórico por thread_id            │   │
│  │                                                   │   │
│  │  LangGraph ReAct Agent:                           │   │
│  │    __start__                                      │   │
│  │        ↓                                         │   │
│  │    call_llm ──(tool call?)──► tools               │   │
│  │        ↑                          │               │   │
│  │        └──────────────────────────┘               │   │
│  │        ↓ (sem tool call)                          │   │
│  │    __end__                                        │   │
│  └────────────────────┬──────────────────────────────┘   │
│                       │                                  │
│  ┌────────────────────▼──────────────────────────────┐   │
│  │  po_ui_search  (tools/po_ui_retriever.py)         │   │
│  │  BM25 nos 333 .md de docs/po-ui                   │   │
│  └───────────────────────────────────────────────────┘   │
└──────────────────────────────────────────────────────────┘
       │                                   │
       ▼  SSE  data: {"answer": "..."}     ▼  JSON {"answer": "..."}
Frontend Angular                    Google Chat
```

---

## 2. Estrutura de Arquivos

```
langgraph/
│
├── .env                        # Segredos (não versionar — use .env.example)
├── .env.example                # Modelo do .env sem segredos reais
├── requirements.txt            # Dependências Python
├── visualize_graph.py          # Script para ver o grafo em Mermaid
│
├── app/                        # Código da aplicação
│   ├── main.py                 # Cria o FastAPI + rate limiting + truststore
│   ├── router.py               # Endpoints POST /chat e POST /chat/sync
│   ├── schemas.py              # Modelos Pydantic (entrada/saída)
│   ├── config.py               # Lê variáveis de ambiente (.env)
│   ├── prompts.py              # Prompts por canal (EDITE AQUI)
│   │
│   ├── factory/
│   │   ├── __init__.py
│   │   └── llm.py              # LLMFactory — cria o LLM certo com classify_error
│   │
│   ├── state/
│   │   ├── __init__.py
│   │   └── agent.py            # AgentState TypedDict (messages + channel)
│   │
│   ├── services/
│   │   └── chatbot.py          # Grafo LangGraph + MemorySaver (lógica principal)
│   │
│   └── tools/
│       ├── __init__.py         # Exporta as tools
│       └── po_ui_retriever.py  # Busca BM25 na doc PO UI
│
├── docs/
│   └── po-ui/                  # 333 arquivos .md (doc oficial PO UI)
│
├── scripts/
│   └── download_po_ui_docs.py  # Atualiza os docs do PO UI
│
└── tests/
    └── test_chat_endpoint.py   # Testes do endpoint
```

---

## 3. Cada Arquivo Explicado

### `app/main.py` — Ponto de entrada

```python
import truststore
truststore.inject_into_ssl()   # ← injeta certs corporativos no Python
```

- Cria a instância `FastAPI` via `create_app()`
- Registra o `router` (inclui `/chat` e `/chat/sync`)
- Configura o `slowapi` (rate limiting)
- O `truststore` resolve o erro de SSL em redes corporativas (proxy auto-assinado)

---

### `app/config.py` — Configurações

Lê o arquivo `.env` e expõe um objeto `settings`:

```python
settings.API_KEY                  # chave que o cliente deve enviar no header X-API-Key
settings.GOOGLE_API_KEY           # key padrão para testes locais (legado)
settings.GOOGLE_CHAT_LLM_MODEL   # provedor LLM para /chat/sync (default: "openrouter")
settings.GOOGLE_CHAT_LLM_API_KEY # chave do provedor acima (obrigatória para /chat/sync sem BYOK)
settings.RATE_LIMIT_PER_MINUTE   # padrão: 30
```

---

### `app/schemas.py` — Contratos de dados

Define o que entra e o que sai dos endpoints:

```python
class ChatRequest(BaseModel):
    message:   str      # "Como usar po-table?"
    model:     str      # "google" | "openai" | "anthropic" | "openrouter"
    api_key:   str      # chave do LLM fornecida pelo usuário (BYOK)
    thread_id: str      # UUID gerado automaticamente — reutilize para multi-turno
    channel:   Literal["dev_assistant", "customer_support"]  # padrão: dev_assistant

class GoogleChatRequest(BaseModel):
    message:   str            # obrigatório
    model:     str | None     # opcional — fallback: GOOGLE_CHAT_LLM_MODEL
    api_key:   str | None     # opcional — fallback: GOOGLE_CHAT_LLM_API_KEY
    thread_id: str            # UUID gerado automaticamente
    channel:   Literal["dev_assistant", "customer_support"]  # padrão: dev_assistant

class ChatResponse(BaseModel):
    answer: str         # resposta gerada pelo LLM
```

> **`ChatRequest`** é usado pelo `/chat` (frontend Angular) — exige model e api_key.  
> **`GoogleChatRequest`** é usado pelo `/chat/sync` (Google Chat) — model e api_key são opcionais, com fallback para variáveis de ambiente.  
> **`thread_id`**: se o frontend repassar o mesmo `thread_id` em chamadas seguintes, o agente lembrará da conversa anterior.  
> **`channel`**: escolhe qual system prompt será usado.

---

### `app/router.py` — Endpoints HTTP

Dois endpoints protegidos pela mesma autenticação e rate limiting:

#### `POST /chat` — streaming (SSE)
Para o **frontend Angular**. Retorna `StreamingResponse` com eventos `data: {"answer": "..."}`.

```
Pedido → autenticar → rate limit → get_chatbot_response() → StreamingResponse (SSE)
```

#### `POST /chat/sync` — resposta única (JSON)
Para o **Google Chat webhook** ou qualquer cliente que não consuma SSE. Retorna `{"answer": "..."}` em um único payload JSON.

Usa `GoogleChatRequest` — campos `model` e `api_key` são **opcionais**:
- Se omitidos, a função `_resolve_llm_config()` resolve via variáveis de ambiente (`GOOGLE_CHAT_LLM_MODEL` e `GOOGLE_CHAT_LLM_API_KEY`)
- Se fornecidos, o cliente usa sua própria chave (BYOK)

```
Pedido → autenticar → rate limit → _resolve_llm_config() → get_full_response() → ChatResponse (JSON)
```

Exemplos de payload:
```json
// Mínimo (usa env vars)
{"message": "O que é po-table?"}

// BYOK (cliente fornece tudo)
{"message": "O que é po-table?", "model": "openai", "api_key": "sk-..."}
```

Se der erro dentro do agente:
- `/chat` captura e envia `data: {"error": "..."}` sem derrubar a conexão
- `/chat/sync` retorna `HTTP 500` com `{"detail": "..."}`

---

### `app/prompts.py` — Prompts por canal

**Este é o arquivo que você vai editar com mais frequência.**

```python
PROMPTS = {
    "dev_assistant":    "Você é especialista em PO UI... Use po_ui_search SEMPRE...",
    "customer_support": "Você é suporte ao cliente da TOTVS... Tom empático...",
}

SYSTEM_PROMPT = PROMPTS["dev_assistant"]  # alias para compatibilidade
```

- Cada canal tem persona e regras diferentes
- Para adicionar um novo canal: adicione uma entrada no dict `PROMPTS` e inclua o valor no `Literal` em `schemas.py`

---

### `app/factory/llm.py` — LLMFactory

Centraliza a criação de LLM clients e o tratamento de erros de provedor:

```python
class LLMFactory:
    @staticmethod
    def build(model: str, api_key: str) -> BaseChatModel:
        # usa importlib para carregar o provider correto
        # openai → ChatOpenAI("gpt-4.1")
        # anthropic → ChatAnthropic("claude-3-7-sonnet-20250219")
        # google → ChatGoogleGenerativeAI("gemini-2.0-flash")

    @staticmethod
    def classify_error(exc: Exception) -> RuntimeError:
        # 401 / API_KEY_INVALID  → "API key inválida. Verifique..."
        # 429 / RESOURCE_EXHAUSTED → "Limite de quota atingido..."
        # outros → RuntimeError(str(exc))
```

Para adicionar um novo provedor: insira uma entrada no dict `_REGISTRY` dentro de `llm.py`.

---

### `app/state/agent.py` — Estado do Agente

Define a estrutura de dados que flui entre os nós do LangGraph:

```python
class AgentState(TypedDict):
    messages: Annotated[List[BaseMessage], add_messages]
    # add_messages ACUMULA — nunca substitui a lista
    channel: str   # "dev_assistant" | "customer_support"
```

O `channel` fica no estado para que os logs de cada nó possam registrá-lo.

---

### `app/services/chatbot.py` — O Agente LangGraph

O arquivo mais importante. Responsável por:

**1. Cache de grafos compilados (`_graph_registry`)**

O grafo é compilado **uma vez** por `(model, api_key)` e reutilizado em todas as requisições seguintes. Isso evita reconstruir o grafo a cada chamada HTTP.

```python
_graph_registry: Dict[Tuple[str, str], _GraphEntry] = {}
```

**2. MemorySaver — conversas multi-turno**

Cada grafo tem seu próprio `MemorySaver`. O histórico é recuperado via `thread_id`:

```python
config = {"configurable": {"thread_id": request.thread_id}}
result = await compiled.ainvoke(init_state, config=config)
```

- **1º turno**: injeta `SystemMessage(prompt do canal) + HumanMessage`
- **Turnos seguintes**: passa só `HumanMessage` — o histórico completo vem do checkpoint

**3. Nó `call_llm` — com logging estruturado**

```python
logger.info(json.dumps({
    "node": "call_llm",
    "event": "invoke_start",
    "channel": channel,
    "messages_in_context": len(msgs),
    "has_tool_calls": bool(tool_calls),
    "tokens": usage_metadata,
}))
```

**4. Nó `tools` — com logging da query**

```python
logger.info(json.dumps({
    "node": "tools",
    "event": "tool_call",
    "tool": tc["name"],
    "args": tc.get("args", {}),  # inclui a query do BM25
}))
```

**5. Fluxo ReAct do grafo**

```python
graph.add_conditional_edges("call_llm", should_continue, {
    "tools": "tools",  # LLM quer buscar docs
    END: END           # LLM já tem a resposta
})
graph.add_edge("tools", "call_llm")  # após busca, volta ao LLM
compiled = graph.compile(checkpointer=checkpointer)
```

**6. Duas saídas públicas**

```python
get_chatbot_response(request) → ChatResponse  # para /chat (SSE)
get_full_response(request)    → str           # para /chat/sync (Google Chat)
```

---

### `app/tools/po_ui_retriever.py` — Busca na Documentação

Carrega os 333 arquivos `.md` de `docs/po-ui/`, divide em chunks de 600 chars e usa **BM25** para retornar os trechos mais relevantes:

```python
@tool
def po_ui_search(query: str) -> str:
    """Search PO UI component documentation."""
    results = retriever.invoke(query)
    return "\n\n---\n\n".join(results)
```

- **BM25** = sem embeddings, sem API extra, funciona offline
- `@lru_cache` garante que o índice é construído só 1x por processo
- Retorna até 4 chunks dos docs mais relevantes
- Se nenhum resultado relevante: retorna mensagem orientadora

---

### `docs/po-ui/` — Base de Conhecimento

333 arquivos Markdown baixados de `https://po-ui.io/llms-generated/`.

Para atualizar quando o PO UI lançar nova versão:
```powershell
python scripts/download_po_ui_docs.py
```

> Esta pasta está no `.gitignore` pois é regenerável. Rode o script no setup do ambiente.

---

## 4. Fluxo Completo de uma Requisição

```
1. Frontend envia:
   POST /chat
   Header: X-API-Key: minha-chave-servidor
   Body: {
     "message": "Como usar po-table?",
     "model": "google",
     "api_key": "AIza...",
     "thread_id": "abc-123",      ← reutilize para multi-turno
     "channel": "dev_assistant"
   }

2. router.py:
   → verifica X-API-Key
   → verifica rate limit (30/min)
   → chama get_chatbot_response(payload)

3. chatbot.py — _get_compiled_graph("google", "AIza..."):
   → se (google, AIza...) não está em cache: LLMFactory.build() + compile()
   → carrega checkpoint do thread_id "abc-123" via MemorySaver
   → 1º turno → init_state = [SystemMessage(dev_assistant_prompt), HumanMessage]
   → 2º turno → init_state = [HumanMessage] (histórico já está no checkpoint)

4. LangGraph — call_llm:
   → loga: channel, qtd mensagens, tipo da última mensagem
   → LLM recebe todo o contexto
   → decide: vou buscar na documentação
   → retorna AIMessage com tool_call: po_ui_search(query="po-table colunas ações")
   → loga: has_tool_calls=True, tool_names=["po_ui_search"], tokens={...}

5. LangGraph — tools:
   → loga: tool="po_ui_search", args={"query": "po-table colunas ações"}
   → BM25 busca nos 333 arquivos
   → encontra po-table.md, po-table-column.md
   → retorna ToolMessage com os trechos

6. LangGraph — call_llm (2ª vez):
   → LLM recebe pergunta + documentação encontrada
   → gera resposta final com código de exemplo
   → retorna AIMessage (sem tool_call) → grafo termina
   → MemorySaver persiste o histórico completo para o thread_id

7. router.py:
   → _extract_content() normaliza o conteúdo (lista Anthropic → string)
   → envia: data: {"answer": "Para usar po-table..."}\n\n
```

---

## 5. Como Rodar Localmente

### Pré-requisitos
- Python 3.11+
- Uma API key do Google AI Studio (gratuito): https://aistudio.google.com/

### Passo 1 — Criar o `.env`

```env
API_KEY=qualquer-chave-que-voce-inventar
GOOGLE_API_KEY=AIzaSy...sua-chave-google
GOOGLE_CHAT_LLM_MODEL=openrouter
GOOGLE_CHAT_LLM_API_KEY=your-provider-key-here
RATE_LIMIT_PER_MINUTE=30
```

> **`API_KEY`** protege o servidor — o cliente envia no header `X-API-Key`.  
> **`GOOGLE_API_KEY`** é usada pelo agente quando o cliente envia `model: "google"`.  
> **`GOOGLE_CHAT_LLM_MODEL`** e **`GOOGLE_CHAT_LLM_API_KEY`** são usados pelo `/chat/sync` quando o cliente não envia model/api_key.  
> Copie o modelo: `cp .env.example .env`

### Passo 2 — Criar ambiente virtual e instalar dependências

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

### Passo 3 — Baixar a documentação do PO UI

```powershell
python scripts/download_po_ui_docs.py
```

> Necessário na primeira vez (pasta `docs/po-ui/` está no `.gitignore`).

### Passo 4 — Subir o servidor

```powershell
python -m uvicorn app.main:app --port 8000 --host 0.0.0.0
```

```
INFO: Application startup complete.
INFO: Uvicorn running on http://0.0.0.0:8000
```

### Passo 5 — Testar via Swagger

Abra: **http://127.0.0.1:8000/docs**

1. Clique em `POST /chat → Try it out`
2. Clique em `Authorize` e informe seu `API_KEY`
3. Envie o body:
```json
{
  "message": "Como usar po-table com ações de editar e excluir?",
  "model": "google",
  "api_key": "AIzaSy...sua-chave-google",
  "thread_id": "minha-conversa-1",
  "channel": "dev_assistant"
}
```

> Para continuar o diálogo, envie a próxima mensagem com o **mesmo `thread_id`**.

### Passo 6 — Testar via Python (SSE)

```python
import httpx

with httpx.stream(
    "POST",
    "http://127.0.0.1:8000/chat",
    headers={"X-API-Key": "sua-api-key-do-servidor"},
    json={
        "message": "Como usar po-table?",
        "model": "google",
        "api_key": "AIzaSy...sua-chave-google",
        "thread_id": "minha-conversa-1",
        "channel": "dev_assistant"
    },
    timeout=60
) as r:
    for line in r.iter_lines():
        if line.startswith("data:"):
            print(line)
```

### Passo 7 — Testar endpoint síncrono (Google Chat)

```python
import httpx

r = httpx.post(
    "http://127.0.0.1:8000/chat/sync",
    headers={"X-API-Key": "sua-api-key-do-servidor"},
    json={
        "message": "O que é o PoButton?",
        "model": "google",
        "api_key": "AIzaSy...sua-chave-google",
        "thread_id": "webhook-thread-1",
        "channel": "customer_support"
    },
    timeout=60
)
print(r.json())  # {"answer": "..."}
```

---

## 6. Visualizar o Grafo LangGraph

```powershell
python visualize_graph.py
```

Imprime o diagrama Mermaid. Cole em **https://mermaid.live** para ver visualmente:

```mermaid
graph TD;
    __start__ --> call_llm;
    call_llm -- tem tool_call --> tools;
    tools --> call_llm;
    call_llm -- sem tool_call --> __end__;
```

---

## 7. Onde Mexer para Cada Mudança

| Quero mudar... | Arquivo | O que editar |
|----------------|---------|-------------|
| Persona / regras do agente | `app/prompts.py` | String no dict `PROMPTS` |
| Adicionar novo canal (ex: `whatsapp`) | `app/prompts.py` + `app/schemas.py` | Nova entrada em `PROMPTS` + `Literal` |
| Adicionar novo provedor LLM | `app/factory/llm.py` | Nova entrada no dict `_REGISTRY` |
| Mudar modelo de um provedor | `app/factory/llm.py` | Chave no dict `_REGISTRY` |
| Adicionar nova tool ao agente | `app/tools/` + `app/services/chatbot.py` | Criar tool + adicionar em `TOOLS` |
| Mudar para checkpointer persistente | `app/services/chatbot.py` | Trocar `MemorySaver` por `AsyncPostgresSaver` |
| Mudar rate limit | `.env` | `RATE_LIMIT_PER_MINUTE` |
| Mudar LLM padrão do /chat/sync | `.env` | `GOOGLE_CHAT_LLM_MODEL` e `GOOGLE_CHAT_LLM_API_KEY` |
| Atualizar docs PO UI | terminal | `python scripts/download_po_ui_docs.py` |
| Adicionar campo novo na requisição | `app/schemas.py` | Novo campo em `ChatRequest` ou `GoogleChatRequest` |

---

## 8. Logs Estruturados

Cada nó do grafo emite logs em formato JSON, legíveis por ferramentas como Datadog, Loki ou CloudWatch:

```json
{"event": "graph_invoke", "thread_id": "abc-123", "channel": "dev_assistant",
 "model": "google", "is_new_thread": true, "user_message_preview": "Como usar po-table?"}

{"node": "call_llm", "event": "invoke_start", "channel": "dev_assistant",
 "messages_in_context": 2, "last_message_type": "HumanMessage"}

{"node": "call_llm", "event": "invoke_done", "has_tool_calls": true,
 "tool_names": ["po_ui_search"], "tokens": {"input_tokens": 150, "output_tokens": 30}}

{"node": "tools", "event": "tool_call", "tool": "po_ui_search",
 "args": {"query": "po-table colunas ações"}}

{"node": "call_llm", "event": "invoke_done", "has_tool_calls": false,
 "tokens": {"input_tokens": 800, "output_tokens": 320}}
```

---

## 9. Erros Comuns

| Erro | Causa | Solução |
|------|-------|---------|
| `401 Unauthorized` | Header `X-API-Key` errado ou ausente | Enviar a mesma key do `API_KEY` do `.env` |
| `429 Too Many Requests` | Ultrapassou 30 req/min | Aguardar ou aumentar `RATE_LIMIT_PER_MINUTE` |
| `SSL CERTIFICATE_VERIFY_FAILED` | Proxy corporativo | Já resolvido com `truststore` em `main.py` |
| `API key inválida` | Chave do provedor incorreta | Verificar a chave em https://aistudio.google.com |
| `Limite de quota atingido` | Quota da API key esgotada | Usar outra key ou aguardar reset diário |
| `Unsupported model` | Nome do provider incorreto | Usar `"google"`, `"openai"` ou `"anthropic"` |
| `docs/po-ui/ vazia` | Docs não baixados | Rodar `python scripts/download_po_ui_docs.py` |
| Conversa sem memória | `thread_id` diferente a cada chamada | Reutilizar o mesmo `thread_id` na sessão |
