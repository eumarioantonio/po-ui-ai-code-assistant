"""Script utilitário para visualizar o grafo LangGraph localmente.

Uso:
    python visualize_graph.py
"""

from __future__ import annotations

import os

os.environ.setdefault("API_KEY", "dev")
os.environ.setdefault("GOOGLE_API_KEY", "dev")

import truststore

truststore.inject_into_ssl()

from typing import Any, Dict, List, TypedDict

from langchain_core.messages import HumanMessage
from langgraph.graph import END, StateGraph


class State(TypedDict):
    messages: List[HumanMessage]
    answer: str


def call_llm(state: State) -> Dict[str, Any]:
    return {"answer": ""}


graph = StateGraph(State)
graph.add_node("call_llm", call_llm)
graph.set_entry_point("call_llm")
graph.add_edge("call_llm", END)
compiled = graph.compile()

print("=" * 50)
print("GRAFO LANGGRAPH — Representação Mermaid")
print("=" * 50)
print(compiled.get_graph().draw_mermaid())

try:
    png_path = "graph.png"
    compiled.get_graph().draw_png(output_file_path=png_path)
    print(f"\nImagem PNG gerada em: {png_path}")
except Exception:
    print("\nPara gerar PNG instale: pip install pygraphviz")
