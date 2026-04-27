"""Chatbot service that runs a ReAct LangGraph agent with PO UI tools.

The agent follows the ReAct pattern:

1. ``call_llm``  – invokes the LLM (with tools bound).  If the model returns
   tool calls, the graph routes to the ``tools`` node; otherwise it ends.
2. ``tools``     – executes the requested tools (e.g. ``po_ui_search``) and
   appends the results as ``ToolMessage`` objects to the state.
3. Back to ``call_llm`` with the enriched context until the LLM produces a
   final answer without tool calls.

This keeps the ``call_llm`` node simple and pure while isolating side‑effects
(RAG search, future tool calls) in the ``tools`` node.
"""

from __future__ import annotations

from typing import Annotated, Any, Dict, List

from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage
from langgraph.graph import END, StateGraph
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode

from app.prompts import SYSTEM_PROMPT
from app.schemas import ChatRequest, ChatResponse
from app.tools import po_ui_search

TOOLS = [po_ui_search]


def _build_llm(request: ChatRequest):
    """Instantiate the appropriate LangChain LLM client.

    The function uses the ``model`` field to decide which provider to use and
    injects the supplied ``api_key``. Only the three main providers required by
    the spec are supported.
    """
    model = request.model
    api_key = request.api_key

    if model == "openai":
        from langchain_openai import ChatOpenAI

        return ChatOpenAI(model="gpt-4.1", api_key=api_key, temperature=0.0)
    if model == "anthropic":
        from langchain_anthropic import ChatAnthropic

        return ChatAnthropic(model="claude-3-7-sonnet-20250219", api_key=api_key, temperature=0.0)
    if model == "google":
        from langchain_google_genai import ChatGoogleGenerativeAI

        return ChatGoogleGenerativeAI(model="gemini-2.0-flash", api_key=api_key, temperature=0.0)
    raise ValueError(f"Unsupported model: {model}")


async def _run_graph(request: ChatRequest) -> str:
    """Build and execute the ReAct LangGraph agent.

    The state uses ``add_messages`` so each node appends to the message list
    rather than replacing it — required for correct multi-turn tool calling.
    """

    llm = _build_llm(request)
    llm_with_tools = llm.bind_tools(TOOLS)

    class State(Dict[str, Any]):
        messages: Annotated[List[BaseMessage], add_messages]

    def call_llm(state: Dict[str, Any]) -> Dict[str, Any]:
        result = llm_with_tools.invoke(state["messages"])
        return {"messages": [result]}

    def should_continue(state: Dict[str, Any]) -> str:
        last = state["messages"][-1]
        if getattr(last, "tool_calls", None):
            return "tools"
        return END

    graph = StateGraph(state_schema=State)
    graph.add_node("call_llm", call_llm)
    graph.add_node("tools", ToolNode(TOOLS))
    graph.set_entry_point("call_llm")
    graph.add_conditional_edges("call_llm", should_continue, {"tools": "tools", END: END})
    graph.add_edge("tools", "call_llm")
    compiled = graph.compile()

    init_state: Dict[str, Any] = {
        "messages": [
            SystemMessage(content=SYSTEM_PROMPT),
            HumanMessage(content=request.message),
        ]
    }
    result = await compiled.ainvoke(init_state)
    raw = result["messages"][-1].content
    # Anthropic returns content as a list of blocks: [{'type': 'text', 'text': '...'}]
    if isinstance(raw, list):
        return "".join(
            block.get("text", "") if isinstance(block, dict) else str(block)
            for block in raw
        )
    return str(raw)


async def get_chatbot_response(request: ChatRequest) -> ChatResponse:
    """Public entry point used by the FastAPI router.

    It runs the LangGraph ReAct agent and wraps the final answer in a
    ``ChatResponse``. Any exception is re‑raised as a ``RuntimeError`` so
    FastAPI can translate it into a 500 response.
    """
    try:
        answer = await _run_graph(request)
        return ChatResponse(answer=answer)
    except Exception as exc:  # pragma: no cover – unexpected errors are logged
        raise RuntimeError(str(exc)) from exc


__all__ = ["get_chatbot_response"]
