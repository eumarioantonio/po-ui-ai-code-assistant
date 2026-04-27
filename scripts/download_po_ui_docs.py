"""Download official PO UI documentation for LLMs.

Fetches https://po-ui.io/llms.txt, extracts all component/service/interface
links and downloads each markdown file into docs/po-ui/.

Usage:
    python scripts/download_po_ui_docs.py
"""

from __future__ import annotations

import re
import sys
import time
from pathlib import Path

import truststore

truststore.inject_into_ssl()

import httpx

LLMS_TXT_URL = "https://po-ui.io/llms.txt"
DOCS_DIR = Path(__file__).parent.parent / "docs" / "po-ui"
REQUEST_DELAY = 0.3  # seconds between requests to be polite


def fetch(client: httpx.Client, url: str) -> str | None:
    try:
        r = client.get(url, timeout=20)
        r.raise_for_status()
        return r.text
    except Exception as exc:
        print(f"  ERRO ao buscar {url}: {exc}")
        return None


def extract_links(llms_txt: str) -> list[tuple[str, str]]:
    """Return list of (name, url) from the llms.txt index."""
    pattern = re.compile(r"\[([^\]]+)\]\((https://po-ui\.io/llms-generated/[^)]+)\)")
    return pattern.findall(llms_txt)


def safe_filename(url: str) -> str:
    """Derive a filesystem-safe filename from the URL path."""
    name = url.split("/llms-generated/")[-1]
    # Replace characters that are problematic on Windows
    name = re.sub(r"[\[\]<>:\"\\|?*]", "_", name)
    return name


def main() -> None:
    DOCS_DIR.mkdir(parents=True, exist_ok=True)

    print(f"Buscando índice: {LLMS_TXT_URL}")
    with httpx.Client(follow_redirects=True) as client:
        index = fetch(client, LLMS_TXT_URL)
        if not index:
            sys.exit("Falha ao baixar llms.txt")

        # Save the index itself
        (DOCS_DIR / "llms-index.md").write_text(index, encoding="utf-8")
        print(f"Índice salvo ({len(index)} chars)")

        links = extract_links(index)
        print(f"Encontrados {len(links)} componentes/serviços/interfaces\n")

        ok = 0
        for name, url in links:
            filename = safe_filename(url)
            dest = DOCS_DIR / filename

            if dest.exists():
                print(f"  [SKIP] {filename}")
                ok += 1
                continue

            content = fetch(client, url)
            if content:
                dest.write_text(content, encoding="utf-8")
                print(f"  [OK]   {filename} ({len(content)} chars)")
                ok += 1
            else:
                print(f"  [FAIL] {filename}")

            time.sleep(REQUEST_DELAY)

    print(f"\nConcluído: {ok}/{len(links)} arquivos em {DOCS_DIR}")


if __name__ == "__main__":
    main()
