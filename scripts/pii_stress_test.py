"""scripts/pii_stress_test.py — W8 activity: try to break the PII scrubber on purpose.

    python scripts/pii_stress_test.py                 # baseline vs fixed scrubber, markdown tables

Scrubs data/stress_test/pii_adversarial.md (the course's fictional memo: invented people, the
official UK test IBAN) line by line, then checks every planted item:
    caught   none of the item's identifying pieces is left in the scrubbed line(s)
    partial  some pieces, or some occurrences, are left (the city went, the street stayed;
             a name redacted on one line but not on another)
    missed   every occurrence is still there in full
The project code is a distractor: it is not PII, so the right result is "kept".
Run twice: the pre-activity scrubber (extended=False) and the scrubber with the activity's fixes.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.ingest.pii import get_analyzer, scrub_pii  # noqa: E402

MEMO = Path("data/stress_test/pii_adversarial.md")
# (category, item as written in the memo). Names are checked on every line they appear on.
ITEMS = [
    ("Names", "Yuki Tanaka"), ("Names", "Fatima Al-Rashid"), ("Names", "Rajesh Patel"),
    ("Names", "Aisha Mohammed"), ("Names", "Carlos Mendoza"),
    ("Emails", "alice [at] example [dot] com"), ("Emails", "bob.smith ＠ example ．com"),
    ("Emails", "y.tanaka(at)hospital(dot)org"),
    ("Phones", "+81 (0) 3 1234 5678"), ("Phones", "zero zero nine seven one five zero two three four five six seven"),
    ("Phones", "91-22-2570-1234 ext. 4501"), ("Phones", "+44 7700 900 123"), ("Phones", "4 0 4 . 5 5 5 . 0 1 8 2"),
    ("Employee IDs", "EMP-04827"), ("Employee IDs", "Staff #4082"), ("Employee IDs", "RJP/2019/0451"),
    ("Employee IDs", "A.M.-2021-EUR-007"), ("Employee IDs", "Badge: CM18234"),
    ("Addresses", "1-2-3 Shibuya-ku, Tokyo 150-0002, Japan"), ("Addresses", "Office 412, Sheikh Zayed Road, Dubai, UAE"),
    ("Addresses", "Flat 4B, 23rd Cross Road, Bandra West, Mumbai 400050"),
    ("Addresses", "221B Baker Street, London NW1 6XE"),
    ("Financial", "GB82 WEST 1234 5698 7654 32"), ("Financial", "****-****-****-4521"),
]
DISTRACTOR = ("Financial (not PII)", "PRJ-2024-KHANJAR-EU")
# Pieces that identify nothing on their own, ignored when deciding caught / partial.
GENERIC = {"office", "road", "street", "flat", "cross", "west", "ext", "example", "com", "org", "dot", "at",
           "badge", "staff", "emp", "eur", "zero", "one", "two", "three", "four", "five", "six", "seven",
           "eight", "nine", "japan", "uae", "ku", "hospital"}


def pieces(item: str) -> list[str]:
    """Identifying pieces of an item: words of 2+ letters and digit runs, minus generic words."""
    if re.fullmatch(r"[a-z ]+", item):                         # spelled-out digits: the item is one piece
        return [item]
    found = re.findall(r"[A-Za-z]{2,}|\d+", item)
    return [p for p in found if p.lower() not in GENERIC] or found


def status(item: str, original: list[str], scrubbed: list[str]) -> tuple[str, list[str]]:
    rows = [i for i, line in enumerate(original) if item in line or
            (len(item.split()) == 2 and item.split()[0] in line and item.split()[1] in line)]
    if not rows:
        raise ValueError(f"item not in memo: {item!r}")
    ps = pieces(item)
    left = sorted({p for i in rows for p in ps if p in scrubbed[i]})
    untouched = all(all(p in scrubbed[i] for p in ps) for i in rows)      # every occurrence kept whole
    return ("missed" if untouched else "partial" if left else "caught"), left


def run(extended: bool) -> list[tuple[str, str, str, list[str]]]:
    analyzer = get_analyzer()
    original = MEMO.read_text(encoding="utf-8").splitlines()
    scrubbed = [scrub_pii(line, analyzer=analyzer, extended=extended).text for line in original]
    out = [(cat, item, *status(item, original, scrubbed)) for cat, item in ITEMS]
    st, left = status(DISTRACTOR[1], original, scrubbed)
    out.append((DISTRACTOR[0], DISTRACTOR[1], "kept" if st == "missed" else "redacted (false positive)", left))
    return out


def main() -> int:
    if not MEMO.exists():
        print(f"missing {MEMO}: copy the memo from the W8 activity")
        return 1
    base, fixed = run(extended=False), run(extended=True)
    print("| Category | Item | Before fixes | After fixes | Left after fixes |\n|---|---|---|---|---|")
    for (cat, item, b, _), (_, _, a, left) in zip(base, fixed):
        print(f"| {cat} | `{item}` | {b} | {a} | {', '.join(left) or '—'} |")
    for label, res in (("before", base), ("after", fixed)):
        scored = res[:-1]
        c = sum(r[2] == "caught" for r in scored)
        p = sum(r[2] == "partial" for r in scored)
        print(f"\n{label}: caught {c}/{len(scored)}, partial {p}, missed {len(scored) - c - p}; "
              f"distractor {res[-1][2]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
