"""LangGraph agent state schema.

``AgentState`` is the single source of truth for everything the graph nodes
read and write. Using a ``TypedDict`` lets LangGraph validate transitions and
lets tools annotate their reducers explicitly.
"""

from __future__ import annotations

from typing import Annotated, List

from langchain_core.messages import BaseMessage
from langgraph.graph.message import add_messages
from typing_extensions import TypedDict


class AgentState(TypedDict):
    """State passed between every node in the ReAct graph.

    Attributes
    ----------
    messages:
        Full conversation history. The ``add_messages`` reducer appends new
        messages instead of replacing the list, which is required for correct
        multi-turn tool calling.
    channel:
        Delivery channel that determines which system prompt is injected.
        Accepted values: ``"dev_assistant"`` | ``"customer_support"``.
    """

    messages: Annotated[List[BaseMessage], add_messages]
    channel: str


__all__ = ["AgentState"]
