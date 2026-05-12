"""Chatbot service — ReAct LangGraph agent with persistence and observability.

Architecture
------------
The agent follows the ReAct pattern compiled once per ``(model, api_key)``
pair and cached in ``_graph_registry``.  Each compiled graph has its own
``MemorySaver`` checkpointer so that conversations identified by
``thread_id`` survive across multiple HTTP requests (in-process memory;
swap the checkpointer for ``AsyncPostgresSaver`` in production).

Graph nodes
~~~~~~~~~~~
1. ``call_llm``  — invokes the LLM with tools bound; logs input context,
   tool-call decisions and token usage.
2. ``tools``     — executes requested tools (e.g. ``po_ui_search``) and
   logs the tool name and query before delegating to ``ToolNode``.
3. Conditional edge: if the last ``AIMessage`` contains tool calls the
   graph loops back through ``tools → call_llm``; otherwise it ends.

Public surface
~~~~~~~~~~~~~~
- ``get_chatbot_response`` — SSE-friendly, used by the FastAPI ``/chat`` router.
- ``get_full_response``    — returns a plain string, used by Google Chat
  webhooks or any non-streaming client.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import Any, Dict, List, Tuple

from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, StateGraph
from langgraph.prebuilt import ToolNode

from app.factory.llm import LLMFactory
from app.prompts import PROMPTS
from app.schemas import ChatRequest, ChatResponse
from app.state.agent import AgentState
from app.tools import po_ui_search

logger = logging.getLogger(__name__)

TOOLS = [po_ui_search]
_tool_node = ToolNode(TOOLS)


# ---------------------------------------------------------------------------
# Graph registry — one compiled graph per (model, api_key)
# ---------------------------------------------------------------------------

@dataclass
class _GraphEntry:
    """Holds the compiled graph and its dedicated checkpointer."""

    compiled: Any
    checkpointer: MemorySaver


_graph_registry: Dict[Tuple[str, str, str | None], _GraphEntry] = {}


def _build_compiled_graph(model: str, api_key: str, model_name: str | None = None) -> _GraphEntry:
    """Instantiate and compile a ReAct LangGraph for the given provider.

    Parameters
    ----------
    model:
        Provider identifier (``"openai"``, ``"anthropic"`` or ``"google"``).
    api_key:
        API key for the provider — used to build the LLM client.
    model_name:
        Optional specific model name override.
    """
    llm = LLMFactory.build(model, api_key, model_name=model_name)
    llm_with_tools = llm.bind_tools(TOOLS)
    checkpointer = MemorySaver()

    # -- Node: call_llm ------------------------------------------------------
    def call_llm(state: AgentState) -> Dict[str, Any]:
        msgs: List[BaseMessage] = state["messages"]
        channel: str = state.get("channel", "dev_assistant")

        logger.info(
            json.dumps({
                "node": "call_llm",
                "event": "invoke_start",
                "channel": channel,
                "messages_in_context": len(msgs),
                "last_message_type": type(msgs[-1]).__name__,
            })
        )

        result = llm_with_tools.invoke(msgs)
        tool_calls = getattr(result, "tool_calls", []) or []
        usage = getattr(result, "usage_metadata", None)

        logger.info(
            json.dumps({
                "node": "call_llm",
                "event": "invoke_done",
                "has_tool_calls": bool(tool_calls),
                "tool_names": [tc["name"] for tc in tool_calls],
                "tokens": usage,
            })
        )
        return {"messages": [result]}

    # -- Node: tools ---------------------------------------------------------
    def tools_node(state: AgentState) -> Dict[str, Any]:
        last = state["messages"][-1]
        for tc in getattr(last, "tool_calls", []) or []:
            logger.info(
                json.dumps({
                    "node": "tools",
                    "event": "tool_call",
                    "tool": tc["name"],
                    "args": tc.get("args", {}),
                })
            )
        return _tool_node.invoke(state)

    # -- Conditional edge ----------------------------------------------------
    def should_continue(state: AgentState) -> str:
        last = state["messages"][-1]
        if getattr(last, "tool_calls", None):
            return "tools"
        return END

    # -- Graph construction --------------------------------------------------
    graph = StateGraph(AgentState)
    graph.add_node("call_llm", call_llm)
    graph.add_node("tools", tools_node)
    graph.set_entry_point("call_llm")
    graph.add_conditional_edges(
        "call_llm", should_continue, {"tools": "tools", END: END}
    )
    graph.add_edge("tools", "call_llm")
    compiled = graph.compile(checkpointer=checkpointer)

    logger.debug(
        json.dumps({"event": "graph_compiled", "model": model})
    )
    return _GraphEntry(compiled=compiled, checkpointer=checkpointer)


def _get_compiled_graph(model: str, api_key: str, model_name: str | None = None) -> _GraphEntry:
    """Return a cached ``_GraphEntry`` or build one on first access."""
    key = (model, api_key, model_name)
    if key not in _graph_registry:
        _graph_registry[key] = _build_compiled_graph(model, api_key, model_name)
    return _graph_registry[key]


# ---------------------------------------------------------------------------
# Content extraction helper
# ---------------------------------------------------------------------------

def _extract_content(message: BaseMessage) -> str:
    """Return a plain string from a message whose content may be a list.

    Anthropic returns ``AIMessage.content`` as a list of typed blocks:
    ``[{'type': 'text', 'text': '...'}, ...]``.  This helper normalises
    that format to a simple string so ``ChatResponse`` validation succeeds
    regardless of the provider.
    """
    raw = message.content
    if isinstance(raw, list):
        return "".join(
            block.get("text", "") if isinstance(block, dict) else str(block)
            for block in raw
        )
    return str(raw)


# ---------------------------------------------------------------------------
# Core graph runner
# ---------------------------------------------------------------------------

async def _run_graph(request: ChatRequest) -> str:
    """Execute the ReAct agent for the given request.

    On the **first turn** of a thread the system prompt for the selected
    channel is prepended.  On subsequent turns only the new ``HumanMessage``
    is passed — the full history is loaded from the ``MemorySaver``
    checkpoint automatically.

    Parameters
    ----------
    request:
        Validated ``ChatRequest`` from the API router.

    Returns
    -------
    str
        The final answer produced by the LLM.
    """
    entry = _get_compiled_graph(request.model, request.api_key, request.model_name)
    compiled = entry.compiled
    config: Dict[str, Any] = {"configurable": {"thread_id": request.thread_id}}

    # Detect first turn — inject system prompt only once per thread
    snapshot = compiled.get_state(config)
    is_new_thread: bool = not snapshot.values.get("messages")

    if is_new_thread:
        system_prompt = PROMPTS.get(request.channel, PROMPTS["dev_assistant"])
        messages: List[BaseMessage] = [
            SystemMessage(content=system_prompt),
            HumanMessage(content=request.message),
        ]
    else:
        messages = [HumanMessage(content=request.message)]

    logger.info(
        json.dumps({
            "event": "graph_invoke",
            "thread_id": request.thread_id,
            "channel": request.channel,
            "model": request.model,
            "is_new_thread": is_new_thread,
            "user_message_preview": request.message[:120],
        })
    )

    init_state: Dict[str, Any] = {
        "messages": messages,
        "channel": request.channel,
    }

    try:
        result = await compiled.ainvoke(init_state, config=config)
    except Exception as exc:
        raise LLMFactory.classify_error(exc) from exc

    return _extract_content(result["messages"][-1])


# ---------------------------------------------------------------------------
# Public entry points
# ---------------------------------------------------------------------------

async def get_chatbot_response(request: ChatRequest) -> ChatResponse:
    """SSE-compatible entry point used by the FastAPI ``/chat`` router.

    Runs the ReAct agent and wraps the answer in ``ChatResponse``.
    Exceptions are re-raised as ``RuntimeError`` so the router's
    ``event_generator`` can serialise them as SSE error events.
    """
    try:
        answer = await _run_graph(request)
        return ChatResponse(answer=answer)
    except Exception as exc:
        raise RuntimeError(str(exc)) from exc


async def get_full_response(request: ChatRequest) -> str:
    """Non-streaming entry point for Google Chat or other sync clients.

    Returns the complete answer as a plain string (no SSE wrapping).
    Useful for Google Chat webhooks that expect a single JSON payload.
    """
    try:
        return await _run_graph(request)
    except Exception as exc:
        raise RuntimeError(str(exc)) from exc


__all__ = ["get_chatbot_response", "get_full_response"]