"""PO UI documentation retriever using BM25 keyword search.

Loads markdown files from ``docs/po-ui/``, splits them into chunks and
exposes a LangChain tool that the LangGraph agent can call to search for
PO UI component documentation.

No external embedding API is required — the search is purely lexical (BM25),
which keeps latency low and avoids extra API calls.
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from typing import List

from langchain_core.documents import Document
from langchain_core.tools import tool
from rank_bm25 import BM25Okapi

DOCS_DIR = Path(__file__).parent.parent.parent / "docs" / "po-ui"
CHUNK_SIZE = 600
CHUNK_OVERLAP = 80


# ---------------------------------------------------------------------------
# Document loading & chunking
# ---------------------------------------------------------------------------

def _load_raw_documents() -> List[Document]:
    """Read all markdown files from the docs directory."""
    docs: List[Document] = []
    for md_file in sorted(DOCS_DIR.glob("*.md")):
        content = md_file.read_text(encoding="utf-8")
        docs.append(Document(
            page_content=content,
            metadata={"source": md_file.name, "component": md_file.stem},
        ))
    return docs


def _split_by_section(doc: Document) -> List[Document]:
    """Split a markdown document on level-2 headings (##)."""
    parts = re.split(r"(?=^## )", doc.page_content, flags=re.MULTILINE)
    chunks: List[Document] = []
    for part in parts:
        part = part.strip()
        if not part:
            continue
        # Further split if the section is too long
        if len(part) <= CHUNK_SIZE:
            chunks.append(Document(page_content=part, metadata=doc.metadata))
        else:
            # Slide a window over the text
            for start in range(0, len(part), CHUNK_SIZE - CHUNK_OVERLAP):
                chunk = part[start: start + CHUNK_SIZE]
                chunks.append(Document(page_content=chunk, metadata=doc.metadata))
    return chunks


def _build_corpus() -> List[Document]:
    raw = _load_raw_documents()
    chunks: List[Document] = []
    for doc in raw:
        chunks.extend(_split_by_section(doc))
    return chunks


# ---------------------------------------------------------------------------
# BM25 retriever
# ---------------------------------------------------------------------------

def _tokenize(text: str) -> List[str]:
    return re.findall(r"\w+", text.lower())


class _BM25Retriever:
    def __init__(self, docs: List[Document]) -> None:
        self._docs = docs
        corpus = [_tokenize(d.page_content) for d in docs]
        self._bm25 = BM25Okapi(corpus)

    def invoke(self, query: str, k: int = 4) -> List[Document]:
        tokens = _tokenize(query)
        scores = self._bm25.get_scores(tokens)
        top_indices = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)
        return [
            self._docs[i]
            for i in top_indices[:k]
            if scores[i] > 0
        ]


@lru_cache(maxsize=1)
def _get_retriever() -> _BM25Retriever:
    """Build the retriever once and cache it for the process lifetime."""
    corpus = _build_corpus()
    return _BM25Retriever(corpus)


# ---------------------------------------------------------------------------
# LangChain tool
# ---------------------------------------------------------------------------

@tool
def po_ui_search(query: str) -> str:
    """Search PO UI component documentation.

    Use this tool whenever the user asks about PO UI components, directives,
    services, properties, events or code examples. Pass a descriptive query
    such as 'how to use po-table with actions' or 'po-modal open method'.

    Returns relevant documentation excerpts from the PO UI knowledge base.
    """
    retriever = _get_retriever()
    results = retriever.invoke(query)

    if not results:
        return (
            "Nenhum resultado encontrado na documentação do PO UI para esta consulta. "
            "Tente reformular a pergunta ou consulte https://po-ui.io."
        )

    formatted = []
    for doc in results:
        source = doc.metadata.get("source", "doc")
        formatted.append(f"### [{source}]\n{doc.page_content}")

    return "\n\n---\n\n".join(formatted)


__all__ = ["po_ui_search"]
