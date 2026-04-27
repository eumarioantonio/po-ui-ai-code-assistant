# Guia Técnico — PO UI AI Code Assistant (Backend)

> Leitura estimada: 15 min  
> Nível: Iniciante em Python/LangGraph

---

## 1. Visão Geral

Este repositório é o **backend** do assistente de IA do PO UI. Ele recebe uma mensagem do frontend, executa um agente LangGraph que busca documentação PO UI e consulta um LLM, e retorna a resposta via streaming (SSE).

```
Frontend Angular
      │
      │  POST /chat  { message, model, api_key }
      │  Header: X-API-Key: <server-key>
      ▼
┌─────────────────────────────────────────┐
│          FastAPI  (app/main.py)         │
│  ┌─────────────────────────────────┐    │
│  │    Router  (app/router.py)      │    │
│  │  • autentica X-API-Key          │    │
│  │  • limita 30 req/min            │    │
│  │  • retorna StreamingResponse    │    │
│  └──────────┬──────────────────────┘    │
│             │                           │
│  ┌──────────▼──────────────────────┐    │
│  │   Chatbot  (services/chatbot.py)│    │
│  │                                 │    │
│  │   LangGraph ReAct Agent:        │    │
│  │                                 │    │
│  │  __start__                      │    │
│  │      ↓                          │    │
│  │  call_llm ──(tool call?)──►tools│    │
│  │      ↑                    │     │    │
│  │      └────────────────────┘     │    │
│  │      ↓ (sem tool call)          │    │
│  │   __end__                       │    │
│  └──────────┬──────────────────────┘    │
│             │                           │
│  ┌──────────▼──────────────────────┐    │
│  │  po_ui_search  (tools/)         │    │
│  │  BM25 nos 333 .md de docs/po-ui │    │
│  └─────────────────────────────────┘    │
└─────────────────────────────────────────┘
      │
      ▼  SSE  data: {"answer": "..."}
Frontend Angular
```

---

## 2. Estrutura de Arquivos

```
langgraph/
│
├── .env                        # Segredos (não versionar)
├── requirements.txt            # Dependências Python
├── visualize_graph.py          # Script para ver o grafo em Mermaid
│
├── app/                        # Código da aplicação
│   ├── main.py                 # Cria o FastAPI + rate limiting
│   ├── router.py               # Define o endpoint POST /chat
│   ├── schemas.py              # Modelos Pydantic (entrada/saída)
│   ├── config.py               # Lê variáveis de ambiente (.env)
│   ├── prompts.py              # System prompt do agente (EDITE AQUI)
│   │
│   ├── services/
│   │   └── chatbot.py          # Grafo LangGraph (lógica principal)
│   │
│   └── tools/
│       ├── __init__.py         # Exporta as tools
│       └── po_ui_retriever.py  # Busca BM25 na doc PO UI
│
├── docs/
│   └── po-ui/                  # 333 arquivos .md (doc oficial PO UI)
│       ├── llms-index.md       # Índice de todos os componentes
│       ├── po-table.md
│       ├── po-button.md
│       └── ...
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
- Registra o `router` do `/chat`
- Configura o `slowapi` (rate limiting)
- O `truststore` resolve o erro de SSL em redes corporativas (proxy)

---

### `app/config.py` — Configurações

Lê o arquivo `.env` e expõe um objeto `settings`:

```python
settings.API_KEY               # chave que o frontend deve enviar no header
settings.GOOGLE_API_KEY        # key padrão para testes locais
settings.RATE_LIMIT_PER_MINUTE # padrão: 30
```

---

### `app/schemas.py` — Contratos de dados

Define o que entra e o que sai do endpoint:

```python
class ChatRequest(BaseModel):
    message: str      # "Como usar po-table?"
    model: str        # "google" | "openai" | "anthropic"
    api_key: str      # chave do LLM fornecida pelo usuário (BYOK)

class ChatResponse(BaseModel):
    answer: str       # resposta gerada pelo LLM
```

O `@validator("model")` garante que só `openai`, `anthropic` ou `google` são aceitos.

---

### `app/router.py` — Endpoint HTTP

O único endpoint é `POST /chat`. Ele faz 3 coisas antes de chamar o agente:

1. **Autenticação** (`verify_api_key`): lê o header `X-API-Key` e compara com `settings.API_KEY`
2. **Rate limiting** (`@limiter.limit("30/minute")`): bloqueia se ultrapassar 30 req/min
3. **Streaming** (`StreamingResponse`): retorna a resposta como SSE

```
Pedido → autenticar → rate limit → chamar chatbot → stream SSE → resposta
```

Se der erro dentro do agente, o endpoint captura e envia `data: {"error": "..."}` em vez de derrubar a conexão.

---

### `app/prompts.py` — Personalidade do agente

**Este é o arquivo que você vai editar com mais frequência.**

```python
SYSTEM_PROMPT = """
Você é um assistente especialista em PO UI...
Use `po_ui_search` SEMPRE que perguntarem sobre componentes.
"""
```

Mude aqui para: ajustar o tom, adicionar regras, restringir tópicos, incluir contexto da versão do PO UI, etc.

---

### `app/services/chatbot.py` — O Agente LangGraph

Este é o arquivo mais importante. Ele:

**1. Monta o LLM certo (`_build_llm`)**
```python
if model == "google":
    return ChatGoogleGenerativeAI(model="gemini-2.0-flash", api_key=api_key)
```

**2. Constrói o grafo ReAct (`_run_graph`)**

```python
llm_with_tools = llm.bind_tools(TOOLS)  # conecta po_ui_search ao LLM
```

O grafo tem 2 nós:
- `call_llm` → chama o LLM. Se ele pedir uma tool, vai para `tools`. Se não, termina.
- `tools` → executa `po_ui_search`, retorna resultado para `call_llm`

```python
graph.add_conditional_edges("call_llm", should_continue, {
    "tools": "tools",  # LLM quer buscar docs → vai para tools
    END: END           # LLM já tem a resposta → termina
})
graph.add_edge("tools", "call_llm")  # depois da busca, volta ao LLM
```

**3. Estado das mensagens**

O estado usa `add_messages` para ACUMULAR mensagens (não substituir):

```
SystemMessage(system_prompt)   # instruções do agente
HumanMessage(pergunta)         # pergunta do usuário
AIMessage(tool_call: search)   # LLM pede uma busca
ToolMessage(resultado_busca)   # resultado do BM25
AIMessage(resposta_final)      # resposta com contexto
```

---

### `app/tools/po_ui_retriever.py` — Busca na Documentação

Carrega os 333 arquivos `.md` de `docs/po-ui/`, divide em chunks de 600 chars e usa **BM25** (busca lexical por palavras-chave) para retornar os trechos mais relevantes.

```python
@tool
def po_ui_search(query: str) -> str:
    """Search PO UI component documentation."""
    results = retriever.invoke(query)
    return "\n\n---\n\n".join(results)
```

- **BM25** = sem embeddings, sem API extra, funciona offline
- O `@lru_cache` garante que o índice é construído só 1x por processo
- Retorna até 4 chunks dos docs mais relevantes

---

### `docs/po-ui/` — Base de Conhecimento

333 arquivos Markdown baixados oficialmente de `https://po-ui.io/llms-generated/`.

Para atualizar quando o PO UI lançar nova versão:
```powershell
python scripts/download_po_ui_docs.py
```

---

## 4. Fluxo Completo de uma Requisição

```
1. Frontend envia:
   POST /chat
   Header: X-API-Key: minha-chave-servidor
   Body: { "message": "Como usar po-table?", "model": "google", "api_key": "AIza..." }

2. router.py:
   → verifica X-API-Key
   → verifica rate limit
   → chama get_chatbot_response(payload)

3. chatbot.py:
   → monta ChatGoogleGenerativeAI(model="gemini-2.0-flash")
   → conecta po_ui_search como tool
   → inicializa estado: [SystemMessage, HumanMessage("Como usar po-table?")]
   → chama call_llm

4. LangGraph — call_llm:
   → LLM recebe as mensagens
   → LLM decide: vou buscar na documentação
   → retorna AIMessage com tool_call: po_ui_search(query="po-table colunas ações")

5. LangGraph — tools:
   → BM25 busca nos 333 arquivos
   → encontra po-table.md, po-table-column.md
   → retorna ToolMessage com os trechos

6. LangGraph — call_llm (2ª vez):
   → LLM recebe pergunta + documentação
   → gera resposta final com código de exemplo
   → retorna AIMessage (sem tool_call) → grafo termina

7. router.py:
   → pega response.answer
   → envia: data: {"answer": "Para usar po-table, você precisa..."}\n\n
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
RATE_LIMIT_PER_MINUTE=30
```

> O `API_KEY` é a chave que protege **o seu servidor** (o frontend vai enviar no header).  
> O `GOOGLE_API_KEY` é a chave que o agente usa para chamar o Gemini.

### Passo 2 — Criar o ambiente virtual e instalar dependências

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

### Passo 3 — Subir o servidor

```powershell
python -m uvicorn app.main:app --port 8000 --host 0.0.0.0
```

Você verá:
```
INFO: Application startup complete.
INFO: Uvicorn running on http://0.0.0.0:8000
```

### Passo 4 — Testar via Swagger

Abra: **http://127.0.0.1:8000/docs**

1. Clique em `POST /chat → Try it out`
2. Clique em `Authorize` e informe seu `API_KEY`
3. Envie o body:
```json
{
  "message": "Como usar po-table com ações de editar e excluir?",
  "model": "google",
  "api_key": "AIzaSy...sua-chave-google"
}
```

### Passo 5 — Testar via Python

```python
import httpx

with httpx.stream(
    "POST",
    "http://127.0.0.1:8000/chat",
    headers={"X-API-Key": "sua-api-key-do-servidor"},
    json={
        "message": "Como usar po-table?",
        "model": "google",
        "api_key": "AIzaSy...sua-chave-google"
    },
    timeout=30
) as r:
    for line in r.iter_lines():
        if line.startswith("data:"):
            print(line)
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

| Quero mudar... | Arquivo |
|----------------|---------|
| Persona / regras do agente | `app/prompts.py` |
| Adicionar novo provedor LLM | `app/services/chatbot.py` → `_build_llm()` |
| Adicionar nova tool ao agente | `app/tools/` + registrar em `TOOLS` no `chatbot.py` |
| Mudar modelo do LLM | `app/services/chatbot.py` → `_build_llm()` |
| Mudar rate limit | `.env` → `RATE_LIMIT_PER_MINUTE` |
| Atualizar docs PO UI | `python scripts/download_po_ui_docs.py` |
| Adicionar campo novo na requisição | `app/schemas.py` → `ChatRequest` |

---

## 8. Erros Comuns

| Erro | Causa | Solução |
|------|-------|---------|
| `401 Unauthorized` | Header `X-API-Key` errado ou ausente | Enviar a mesma key do `API_KEY` do `.env` |
| `429 Too Many Requests` | Ultrapassou 30 req/min | Aguardar ou aumentar `RATE_LIMIT_PER_MINUTE` |
| `SSL CERTIFICATE_VERIFY_FAILED` | Proxy corporativo | Já resolvido com `truststore` em `main.py` |
| `429 RESOURCE_EXHAUSTED` (Google) | Quota da API key esgotada | Usar outra key ou aguardar reset |
| `404 NOT_FOUND` (Google) | Nome do modelo inválido | Verificar modelo em `chatbot.py` → `_build_llm()` |
