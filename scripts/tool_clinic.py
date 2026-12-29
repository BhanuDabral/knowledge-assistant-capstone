"""scripts/tool_clinic.py — the W13 tool-design clinic (hands-on drill; course code + capstone tools).

Tool design is ~80% of agent reliability, and most selection failures come from
badly-designed tools. This drill gives you six broken tool definitions, each
violating one of the four principles. For each: read it, decide which principle
it breaks, and check yourself. A built-in linter checks any tool against all four
principles — run it on the good reference tools and on your own rewrites.

    python -m scripts.tool_clinic list                 # the six broken tools
    python -m scripts.tool_clinic run C1               # show C1's definition
    python -m scripts.tool_clinic grade C1 naming      # check the principle
    python -m scripts.tool_clinic lint good            # lint the 4 capstone tools (all pass)
    python -m scripts.tool_clinic lint C1              # lint a broken tool (see the failure)
    python -m scripts.tool_clinic run-all             # used by smoke_test
    python -m scripts.tool_clinic answers             # answer key (instructors)

The four principles: NAMING · SCHEMA · DESCRIPTION · IDEMPOTENCY.

Capstone changes: `lint good` lints the capstone's four tools (incl. search_documents); a CLI block
(the notebook dropped it); and one linter fix: a parameter counts as typed when its JSON schema has
"anyOf"/"oneOf"/"allOf"/"enum"/"$ref", not only "type". Pydantic renders Optional[...] fields as anyOf,
so the course's check failed correctly typed optional parameters (search_documents' publisher, min_year).
"""
from __future__ import annotations

import sys
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


PRINCIPLES = ("naming", "schema", "description", "idempotency")

_VERBS = {"search", "query", "calculate", "compute", "get", "fetch", "list", "find",
          "lookup", "count", "create", "update", "delete", "send", "check", "read",
          "summarize", "translate", "convert", "resolve", "retrieve", "escalate"}   # W20: escalate_to_human
_VAGUE = {"data", "handle", "do", "run", "process", "tool", "thing", "stuff", "manage",
          "info", "helper", "action", "execute"}
_CUES = ("use this", "use it", "use when", "only use", "returns", "do not use",
         "call this", "use only")
_OVERBROAD = ("any information", "anything the user", "all questions", "any question",
              "everything", "whatever the user")


_TYPE_KEYS = ("type", "anyOf", "oneOf", "allOf", "enum", "$ref")


def _typed(prop: dict) -> bool:
    """A JSON-schema property declares a type: "type" (not "any"), or a union / enum / reference."""
    if prop.get("type") == "any":
        return False
    return any(prop.get(k) for k in _TYPE_KEYS)


# ─── a tool "spec" the linter understands ───────────────────────────────────
@dataclass
class ToolSpec:
    name: str
    description: str
    properties: dict          # {field: {"type": "..."}}  (JSON-schema style)
    required: list = field(default_factory=list)
    idempotent: object = None       # True / False / None (None = not declared)
    has_side_effects: bool = False


def lint(spec: ToolSpec) -> list[tuple[str, bool, str]]:
    """Check a tool spec against the four principles → [(principle, ok, detail)]."""
    out = []

    # 1 · naming
    n = spec.name
    verb = n.split("_")[0] if n else ""
    if not n or not n.replace("_", "").isalnum() or n != n.lower():
        out.append(("naming", False, f"'{n}' should be lower snake_case"))
    elif verb in _VAGUE or n in _VAGUE:
        out.append(("naming", False, f"'{n}' is vague/overloaded — start with a specific verb"))
    elif verb not in _VERBS:
        out.append(("naming", False, f"'{n}' doesn't start with a clear action verb"))
    else:
        out.append(("naming", True, f"'{n}' is a clear verb-first name"))

    # 2 · schema
    props = spec.properties or {}
    if not props:
        out.append(("schema", False, "no parameters defined"))
    else:
        untyped = [k for k, v in props.items() if not _typed(v)]
        if untyped:
            out.append(("schema", False, f"untyped parameter(s): {', '.join(untyped)}"))
        else:
            out.append(("schema", True, "all parameters are typed"))

    # 3 · description
    d = (spec.description or "").lower()
    if len(d) < 40:
        out.append(("description", False, "description too short to guide tool choice"))
    elif not any(c in d for c in _CUES):
        out.append(("description", False, "no 'when to use' guidance for the model"))
    elif any(b in d for b in _OVERBROAD):
        out.append(("description", False, "over-broad — will be chosen for everything"))
    else:
        out.append(("description", True, "clear, scoped, model-facing description"))

    # 4 · idempotency
    if spec.idempotent is None:
        out.append(("idempotency", False, "idempotency not declared"))
    elif spec.has_side_effects and spec.idempotent is True:
        out.append(("idempotency", False, "has side effects but marked idempotent — retries unsafe"))
    else:
        out.append(("idempotency", True, "idempotency declared correctly"))

    return out


# ─── the six broken tools (each primarily breaks ONE principle) ─────────────
@dataclass(frozen=True)
class Case:
    id: str
    title: str
    symptom: str
    principle: str          # ANSWER KEY
    why: str
    fix: str
    spec: ToolSpec


CASES: list[Case] = [
    Case("C1", "The tool called 'data'",
         "The model almost never calls it, and when it does, for the wrong things.",
         "naming",
         "'data' is a noun, not an action, and tells the model nothing about what it does.",
         "Rename to a specific verb phrase, e.g. get_weather or fetch_exchange_rate.",
         ToolSpec("data", "Use this to get the weather for a city. Returns the current "
                          "temperature and conditions. Do not use it for forecasts.",
                  {"city": {"type": "string"}}, ["city"], idempotent=True)),
    Case("C2", "The loose schema",
         "The model passes wrong or missing arguments, and calls fail at runtime.",
         "schema",
         "Parameters are untyped, so the model can't tell what shape of input is expected.",
         "Type every parameter, mark required ones, give optionals defaults (use Pydantic).",
         ToolSpec("fetch_records", "Use this to fetch records from the orders database by "
                                   "filter. Returns matching order rows. Only for order data.",
                  {"filter": {}, "limit": {}}, [], idempotent=True)),
    Case("C3", "The silent description",
         "The model can't tell when to pick it versus another tool.",
         "description",
         "‘Gets the status.’ says nothing about WHEN to use the tool or what it returns.",
         "Write a model-facing description with a clear 'use this when…' and what it returns.",
         ToolSpec("get_status", "Gets the status.",
                  {"service": {"type": "string"}}, ["service"], idempotent=True)),
    Case("C4", "The unsafe retry",
         "On a retry after a timeout, users receive duplicate notifications.",
         "idempotency",
         "It sends a message (a side effect) but is marked idempotent, so the loop retries it "
         "freely — sending twice.",
         "Mark it non-idempotent and note the side effect; add a dedupe key before retrying.",
         ToolSpec("send_notification", "Use this to send a notification to a user by id. "
                                       "Returns a delivery receipt. Use only when asked to notify.",
                  {"user_id": {"type": "string"}, "message": {"type": "string"}},
                  ["user_id", "message"], idempotent=True, has_side_effects=True)),
    Case("C5", "The overloaded 'handle'",
         "One tool tries to do three jobs; the model picks it unpredictably.",
         "naming",
         "'handle' is vague and the tool does several things — the model can't reason about it.",
         "Split into separate, single-purpose tools, each with a specific verb name.",
         ToolSpec("handle", "Use this to handle a support request: it can look up an order, "
                            "issue a refund, or email the customer. Returns a result.",
                  {"request": {"type": "string"}}, ["request"], idempotent=True)),
    Case("C6", "The catch-all description",
         "It gets selected for almost every question, crowding out better tools.",
         "description",
         "The description claims it answers ANY question, so the model reaches for it by default.",
         "Scope the description to exactly what it does; say what NOT to use it for.",
         ToolSpec("lookup_info", "Use this to look up any information the user asks for, on any "
                                 "topic, at any time. Returns an answer.",
                  {"query": {"type": "string"}}, ["query"], idempotent=True)),
]
_BY_ID = {c.id: c for c in CASES}


# ─── good reference tools (should lint clean) ───────────────────────────────
def _good_specs() -> list[ToolSpec]:
    from src.agents.agent import default_tools
    from src.pipeline.settings import Settings
    specs = []
    for t in default_tools(None, Settings(use_fake=True), offline_web=True,      # schemas only: no index needed
                           tool_set="better"):                                   # W20: the two new tools too
        s = t.parameters_schema()
        specs.append(ToolSpec(t.name, t.description, s.get("properties", {}),
                              s.get("required", []), idempotent=t.idempotent,
                              has_side_effects=t.has_side_effects))
    return specs


# ─── CLI ────────────────────────────────────────────────────────────────────
def _print_lint(name: str, spec: ToolSpec):
    print(f"\nlint · {name}")
    for principle, ok, detail in lint(spec):
        print(f"  {'✓' if ok else '✗'} {principle:<12} {detail}")


def cmd_list():
    print("Tool-design clinic — six broken tools. Which principle does each break?\n")
    for c in CASES:
        print(f"  {c.id}  {c.title}")
        print(f"      symptom: {c.symptom}")
    print(f"\nPrinciples: {' · '.join(PRINCIPLES)}")
    print(f"Run one:  python -m scripts.tool_clinic run {CASES[0].id}")


def cmd_run(cid: str):
    c = _BY_ID[cid]
    print(f"\n### {c.id} — {c.title}")
    print(f"SYMPTOM: {c.symptom}\n")
    print("TOOL DEFINITION:")
    print(f"  name:        {c.spec.name}")
    print(f"  description: {c.spec.description}")
    print(f"  parameters:  {c.spec.properties}  required={c.spec.required}")
    print(f"  idempotent:  {c.spec.idempotent}   has_side_effects: {c.spec.has_side_effects}")
    print(f"\nWhich principle does this break? "
          f"python -m scripts.tool_clinic grade {c.id} <{'|'.join(PRINCIPLES)}>")


def cmd_grade(cid: str, guess: str) -> int:
    c = _BY_ID[cid]
    g = (guess or "").strip().lower()
    if g not in PRINCIPLES:
        print(f"'{guess}' is not a principle. Pick: {', '.join(PRINCIPLES)}."); return 1
    if g == c.principle:
        print(f"✓ Correct — {c.principle}.\n  Why: {c.why}\n  Fix: {c.fix}"); return 0
    print(f"✗ Not {g}. Re-read the definition and try again — run the linter for a hint: "
          f"python -m scripts.tool_clinic lint {cid}"); return 1


def cmd_lint(target: str):
    if target == "good":
        for spec in _good_specs():
            _print_lint(spec.name + " (reference)", spec)
    elif target in _BY_ID:
        _print_lint(target, _BY_ID[target].spec)
    else:
        print(f"unknown target '{target}' — use 'good' or one of {list(_BY_ID)}")


def cmd_run_all():
    for spec in _good_specs():
        assert all(ok for _, ok, _ in lint(spec)), f"reference tool {spec.name} should lint clean"
    for c in CASES:
        principles_failed = {p for p, ok, _ in lint(c.spec) if not ok}
        assert c.principle in principles_failed, f"{c.id} should fail {c.principle}"
    print(f"  reference tools lint clean · all {len(CASES)} broken tools reproduce their flaw")


def cmd_answers():
    print("ANSWER KEY (instructors)\n")
    for c in CASES:
        print(f"{c.id} — {c.title}\n   principle: {c.principle}\n   why: {c.why}\n   fix: {c.fix}\n")


def main(argv: list[str]) -> int:
    if not argv or argv[0] == "list":
        cmd_list()
    elif argv[0] == "run" and len(argv) == 2 and argv[1] in _BY_ID:
        cmd_run(argv[1])
    elif argv[0] == "grade" and len(argv) == 3 and argv[1] in _BY_ID:
        return cmd_grade(argv[1], argv[2])
    elif argv[0] == "lint" and len(argv) == 2:
        cmd_lint(argv[1])
    elif argv[0] == "run-all":
        cmd_run_all()
    elif argv[0] == "answers":
        cmd_answers()
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
