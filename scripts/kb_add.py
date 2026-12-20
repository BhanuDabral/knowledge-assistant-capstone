"""scripts/kb_add.py — M2: add a NEW document to the live knowledge base.

    python -m scripts.kb_add "data/corpus/raw/<new document>.pdf"             # parse → chunk → scrub → embed → insert
    python -m scripts.kb_add "data/corpus/raw/<new document>.pdf" --dry-run   # what would change, $0

Refuses a document that already has live chunks (use scripts/kb_update.py). Clears the semantic cache
afterwards and logs the change in docs/kb-changelog.md. The work is done by scripts/update_document.py
(W10; docs/runbooks/document_update.md); this is the brief's name for its "add" path.
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts.update_document import main, parse_args  # noqa: E402


def build_argv(argv: list[str]) -> list[str]:
    return [*argv, "--only", "add"]


if __name__ == "__main__":
    sys.exit(asyncio.run(main(parse_args(build_argv(sys.argv[1:])))))
