"""scripts/kb_update.py — M2: replace a document that is already in the live knowledge base.

    python -m scripts.kb_update "data/corpus/raw/MAS Notice FSM-N05.pdf"              # new version goes live
    python -m scripts.kb_update "data/corpus/raw/MAS Notice FSM-N05.pdf" --dry-run    # what would change, $0
    python -m scripts.kb_update "MAS Notice FSM-N05.pdf" --history                    # versions + tombstone times
    python -m scripts.kb_update "MAS Notice FSM-N05.pdf" --restore 1796000000.123     # roll back to a version

Consistency (DR #2 fix): embed the new version first, insert it (all or nothing), then tombstone the old
chunks, then clear the semantic cache even if a step failed. The document is never without a live version;
the old chunks are kept with deleted_at, so an update can be rolled back. Refuses a document with no live
chunks (use scripts/kb_add.py). The work is done by scripts/update_document.py (W10).
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts.update_document import main, parse_args  # noqa: E402


def build_argv(argv: list[str]) -> list[str]:
    return [*argv, "--only", "update"]


if __name__ == "__main__":
    sys.exit(asyncio.run(main(parse_args(build_argv(sys.argv[1:])))))
