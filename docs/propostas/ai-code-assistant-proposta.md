# Proposta: PO UI AI Code Assistant

> **Versão:** 1.0  
> **Data:** 31/03/2026  
> **Status:** Proposta para Avaliação

---

## 1. Visão Geral do Produto

O **PO UI AI Code Assistant** é uma ferramenta integrada ao portal de documentação do PO UI que permite aos desenvolvedores interagir com agentes de IA generativa para:

- ✅ Gerar código PO UI a partir de descrições em linguagem natural
- ✅ Obter exemplos de implementação de componentes
- ✅ Receber sugestões de otimização e boas práticas
- ✅ Consultar documentação contextualizada

---

## 2. Modelo de Negócio

### 2.1 Custos

| Custo | Responsável |
|-------|-------------|
| Hospedagem do agente (LangGraph) | TOTVS/PO UI |
| Infraestrutura de API | TOTVS/PO UI |
| **Tokens LLM** | **Usuário final** |

> ** Modelo BYOK (Bring Your Own Key):** O usuário fornece sua própria API Key do provedor de sua escolha, arcando com os custos de tokens diretamente com o provedor LLM.

### 2.2 Benefícios para a TOTVS/PO UI

- Aumento da adoção do PO UI (onboarding mais rápido)
- Redução de tickets de suporte sobre implementação
- Diferencial competitivo no ecossistema Angular
- Geração de leads qualificados

---

## 3. Arquitetura

### 3.1 Visão Geral

```
┌─────────────────────────────────────────────────────────────────┐
│                        Portal PO UI                             │
│  ┌─────────────────────────────────────────────────────────┐   │
│  │              AI Code Assistant (Angular)                 │   │
│  │  • Componente de Chat                                    │   │
│  │  • Configuração de LLM (API Key + Modelo)               │   │
│  │  • PoStorage (persistência local, criptografado)        │   │
│  └─────────────────────────────────────────────────────────┘   │
└────────────────────────────┬────────────────────────────────────┘
                             │ POST + SSE/WebSocket
                             ▼
┌─────────────────────────────────────────────────────────────────┐
│              Backend - FastAPI (Outro Repositório)             │
│  • LangGraph Agent (orquestração de nós)                       │
│  • Ferramentas PO UI (tools)                                   │
│  • Stateless (sem sessão, credenciais por requisição)          │
└────────────────────────────┬────────────────────────────────────┘
                             │
                             ▼
┌─────────────────────────────────────────────────────────────────┐
│                    Provedores LLM                               │
│  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌──────────┐       │
│  │ OpenAI   │  │Anthropic │  │ Google   │  │  Azure   │       │
│  │ GPT-4o   │  │ Claude   │  │ Gemini   │  │OpenAI    │       │
│  └──────────┘  └──────────┘  └──────────┘  └──────────┘       │
│                                                                 │
│  🔑 API Key fornecida pelo usuário (BYOK)                      │
└─────────────────────────────────────────────────────────────────┘
```

### 3.2 Fluxo de Dados

```
┌──────────────┐     ┌──────────────┐     ┌──────────────┐     ┌──────────────┐
│   Frontend   │────▶│  FastAPI     │────▶│  LangGraph   │────▶│     LLM      │
│   PO UI      │     │   Backend    │     │    Agent     │     │  Provider    │
└──────────────┘     └──────────────┘     └──────────────┘     └──────────────┘
       │                    │                    │                    │
       │ 1. Prompt +        │                    │                    │
       │    API Key         │                    │                    │
       │    Modelo          │                    │                    │
       │                    │                    │                    │
       │              2. Recebe POST            │                    │
       │              (inicializa grafo)        │                    │
       │                    │                    │                    │
       │              3. Executa nós do grafo:  │                    │
       │              • pesquisa docs           │                    │
       │              • análise contexto        │                    │
       │              • geração resposta        │                    │
       │                    │                    │                    │
       │◀───────────────────┼────────────────────┤                    │
       │    4. Streaming    │                    │                    │
       │    (SSE/WebSocket) │                    │                    │
       │    step-by-step    │                    │                    │
       │                    │                    │                    │
       ▼                    ▼                    ▼                    ▼
```

**Passos detalhados:**

1. **Coleta (Frontend):** Usuário insere prompt via `po-input` e seleciona modelo via `po-select`
2. **Envio:** POST para FastAPI com `{ prompt, apiKey, modelName }`
3. **Inicialização:** Backend recebe credenciais e inicializa o grafo LangGraph
4. **Processamento:** LG executa os nós (ex: pesquisa → análise → resposta)
5. **Streaming:** API envia cada passo do grafo de volta ao Angular via **SSE (Server-Sent Events)** ou WebSocket

### 3.3 Frontend - Streaming de Dados

> ⚠️ **Importante:** Para exibir os inputs e outputs seguindo a lógica do LangGraph, não podemos usar um serviço HTTP comum. Utilizaremos **streaming de dados** (SSE ou WebSocket) para exibir em tempo real:
> - Tokens sendo gerados
> - Logs de cada nó executado
> - Código sendo renderizado progressivamente

### 3.4 Desafio: Exibição do Grafo

Para visualizar a execução do agente, pretendemos usar:

| Biblioteca | Descrição |
|------------|-----------|
| **Mermaid.js** | Renderiza diagramas a partir de texto (Markdown-like) |
| **ngx-graph** | Angular-native, visualização interativa de grafos |

> 📌 **Decisão pendente:** Qual biblioteca melhor atende às necessidades de visualização step-by-step?

### 3.5 Segurança - Backend Stateless

| Medida | Descrição |
|--------|-----------|
| **Criptografia local** | API Key armazenada no PoStorage com base64 + salt |
| **Stateless** | Backend não armazena credenciais; cada requisição envia as credenciais |
| **Validação** | Backend valida formato da API Key antes de usar |
| **HTTPS** | Toda comunicação deve ser sobre TLS |
| **Headers seguros** | CORS configurado, rate limiting, input sanitization |

---

## 4. Funcionalidades Planejadas

### 4.1 Tela de Configuração Inicial

Na primeira utilização, o usuário deve configurar:

- **Provedor LLM**: OpenAI, Anthropic (Claude), Google (Gemini), Azure OpenAI
- **Modelo**: Lista filtrada por provedor selecionado
- **API Key**: Campo seguro para inserção da chave

> 💡 A configuração é armazenada localmente (IndexedDB via PoStorage) e criptografada com base64 + salt.

### 4.2 Interface de Chat

- Campo de input para descrição em linguagem natural
- Histórico de mensagens com rolagem
- Destaque de código gerado (syntax highlighting)
- Botão para copiar código gerado
- Indicador de "processando" durante requisições

### 4.3 Contexto PO UI

O agente terá acesso a:

- Versão instalada do PO UI
- Componentes disponíveis
- Documentação técnica
- Exemplos de uso

---

## 5. Provedores LLM Suportados

| Provider | Modelos Disponíveis | Formato API Key |
|----------|---------------------|-----------------|
| **OpenAI** | GPT-4o, GPT-4o Mini, GPT-4 Turbo | `sk-...` |
| **Anthropic** | Claude 3.5 Sonnet, Claude 3.5 Haiku | `sk-ant-...` |
| **Google** | Gemini 2.0 Flash, Gemini 1.5 Pro | Chave API Google |
| **Azure OpenAI** | Modelos部署 no Azure | Endpoint + Key |

---

## 6. Estimativa de Esforço

### Frontend (Angular/PO UI) - Este repositório

| Tarefa | Estimativa |
|--------|------------|
| Componente de Chat | 3 dias |
| Tela de Configuração | 2 dias |
| Integração com API | 2 dias |
| Testes unitários | 2 dias |
| **Total** | **9 dias** |

### Backend (LangGraph) - Outro repositório

| Tarefa | Estimativa |
|--------|------------|
| Setup LangGraph + LangChain | 3 dias |
| Ferramentas PO UI (tools) | 5 dias |
| Integração múltiplos providers | 3 dias |
| Endpoint REST | 2 dias |
| **Total** | **13 dias** |

---

## 7. Riscos e Mitigações

| Risco | Impacto | Mitigação |
|-------|---------|-----------|
| Custos de API muito altos | Médio | Limitar tokens por requisição, cache |
| Queda de provedores LLM | Alto | Fallback entre providers |
| Keys expostas em client | Crítico | Criptografia + nunca enviar ao backend |
| Respostas imprecisas | Médio | Contexto RAG com documentação PO UI |

---

## 8. Próximos Passos

1. ✅ **Esta proposta** para validação da PO
2. ⬜ Definir prioridade no backlog
3. ⬜ Criar especificação técnica detalhada
4. ⬜ Implementar frontend no portal
5. ⬜ Implementar agente LangGraph
6. ⬜ Testes integrados
7. ⬜ Deploy em ambiente staging
8. ⬜ Release

---

## 9. Perguntas para a PO

1. O modelo de custo BYOK faz sentido para o produto?
2. Qual a prioridade relativa vs outras iniciativas do time?
3. Devemos limitar o uso por usuário (rate limiting)?
4. Precisamos de analytics para entender os prompts mais comuns?

---

## 10. Referências

- Repositório atual: `po-angular/projects/portal/src/app/tools/ai-code-assistant/`
- PO UI v21: https://po-ui.io
- LangGraph: https://langchain-ai.github.io/langgraph/
- Documentação de APIs PO UI já existente

---

> 📬 **Contato:** Mario AJ (Desenvolvedor Front-end)  
> 💬 Para dúvidas sobre esta proposta, entrar em contato pelo canal do time.