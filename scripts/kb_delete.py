"""scripts/kb_delete.py — M2: retire a document from the live knowledge base.

    python -m scripts.kb_delete "MAS Notice FSM-N05.pdf"              # tombstone every live chunk of it
    python -m scripts.kb_delete "MAS Notice FSM-N05.pdf" --dry-run    # how many chunks would go, nothing written

A soft delete: the chunks get a deleted_at timestamp and every search filters them out at once; the points
are kept, so `python -m scripts.kb_update "<file>" --history / --restore <time>` can bring the document
back. The semantic cache is cleared afterwards, so no cached answer still quotes it. The work is done by
scripts/update_document.py --remove (W10).
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts.update_document import main, parse_args  # noqa: E402


def build_argv(argv: list[str]) -> list[str]:
    return [*argv, "--remove"]


if __name__ == "__main__":
    sys.exit(asyncio.run(main(parse_args(build_argv(sys.argv[1:])))))
