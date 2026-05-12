# ADR: Estratégia de Streaming para o PO UI AI Code Assistant

## Status

Aceito

## Contexto

O backend do PO UI AI Code Assistant precisa entregar respostas de LLM ao frontend Angular. Respostas de LLMs são geradas token a token e podem levar de 2 a 30 segundos dependendo da complexidade. O sistema atende dois canais:

1. **Frontend Angular** — interface interativa onde o usuário espera feedback progressivo
2. **Google Chat webhook** — espera resposta JSON completa em uma única chamada

Precisamos definir o mecanismo de transporte para o canal Angular, considerando a infraestrutura existente (FastAPI, proxies corporativos, load balancers TOTVS).

## Alternativas Avaliadas

### 1. Server-Sent Events (SSE)

Protocolo HTTP unidirecional (servidor → cliente) sobre uma conexão HTTP/1.1 persistente. O servidor envia eventos `data:` progressivamente.

### 2. WebSocket

Protocolo bidirecional full-duplex sobre TCP. Requer upgrade de conexão HTTP → WS.

### 3. Long Polling

Cliente faz requisições HTTP repetidas; o servidor segura a resposta até ter dados ou timeout.

## Critérios de Decisão

| Critério | Peso |
|---|---|
| Complexidade de implementação no FastAPI | Alto |
| Compatibilidade com Angular HttpClient | Alto |
| Suporte a proxies corporativos e load balancers | Alto |
| Adequação ao fluxo unidirecional (LLM → cliente) | Médio |
| Suporte nativo no FastAPI/Starlette | Médio |
| Impacto na infraestrutura existente | Médio |

## Matriz Comparativa

| Critério | SSE | WebSocket | Long Polling |
|---|---|---|---|
| Complexidade FastAPI | Baixa (`StreamingResponse`) | Média (endpoint WS dedicado, gerenciamento de conexões) | Alta (estado entre requests, correlação) |
| Angular HttpClient | Nativo (`EventSource` ou `fetch` com ReadableStream) | Requer lib adicional ou wrapper | Nativo (polling loop) |
| Proxies corporativos | ✅ Passa como HTTP normal | ⚠️ Muitos proxies bloqueiam upgrade WS | ✅ HTTP normal |
| Load balancers | ✅ Sticky session não necessária | ⚠️ Requer sticky session ou Redis pub/sub | ✅ Stateless |
| Fluxo unidirecional | ✅ Projetado para isso | ⚠️ Overkill — bidirecional desnecessário | ⚠️ Simula streaming com overhead |
| Suporte FastAPI | ✅ `StreamingResponse` nativo | ✅ `WebSocket` nativo | ❌ Implementação manual |
| Reconexão automática | ✅ `EventSource` reconecta nativamente | ❌ Implementação manual | ❌ Implementação manual |
| Latência first-byte | Baixa (stream imediato) | Baixa (após handshake) | Alta (espera resposta completa ou chunk) |

## Decisão

**Manter Server-Sent Events (SSE)** como mecanismo de streaming para o canal Angular.

### Justificativa

1. **Simplicidade** — `StreamingResponse` do FastAPI/Starlette é a implementação mais direta. Zero dependências adicionais.

2. **Compatibilidade corporativa** — SSE trafega como HTTP padrão. Proxies corporativos da TOTVS (que frequentemente bloqueiam WebSocket) não interferem.

3. **Adequação ao caso de uso** — O fluxo é estritamente unidirecional (LLM → cliente). WebSocket adiciona complexidade bidirecional sem benefício.

4. **Angular** — `EventSource` é API nativa do browser. Alternativa: `fetch()` com `ReadableStream` para controle fino. Ambos funcionam sem libs extras.

5. **Reconexão** — `EventSource` reconecta automaticamente em caso de queda, com `Last-Event-ID` para retomada.

6. **Endpoint `/chat/sync` já resolve o Google Chat** — Canais que não suportam streaming usam o endpoint síncrono dedicado.

## Consequências

### Positivas
- Implementação já existente e funcional (`POST /chat` com `StreamingResponse`)
- Nenhuma mudança de infraestrutura necessária
- Frontend Angular pode consumir com API nativa do browser
- Compatível com qualquer proxy HTTP

### Negativas
- Limite de ~6 conexões SSE simultâneas por domínio no browser (HTTP/1.1) — mitigado com HTTP/2
- Sem canal de volta (cliente → servidor) durante o stream — não necessário para o caso de uso atual
- Se no futuro precisarmos de interação bidirecional em tempo real (ex: cancelar geração mid-stream), será necessário reavaliar

### Riscos mitigados
- **Timeout de proxy:** Configurar `X-Accel-Buffering: no` no nginx e keep-alive adequado
- **Conexões órfãs:** FastAPI/Starlette detecta desconexão do cliente e cancela o generator
