"""src/debug/replay.py — W22: record an agent run's DECISIONS, then replay them with no model call.

    record   RecordingRouter wraps the real router and notes every decision: which tool, which arguments, or the answer
    replay   ReplayRouter hands the same decisions back in order; the tools, defenses and guards run for real

Why decisions and not everything: temperature 0 does not make a multi-step agent repeatable, so a failure seen once
may not come back. The model's decisions are the only part that varies; with them fixed, the run is repeatable and a
bug can be debugged. Freezing the tool output too would hide the tool bugs we are looking for.

The course's version (W22 Notebook 1) was a 4-step toy. On the real agent four things needed care:
  • the planner is a model call too (W17), so plan() is recorded and replayed as well as route();
  • the cost cap reads the running cost (W16), so a replay returns the RECORDED cost to keep control flow the same.
    Nothing is spent on the model;
  • a replay must not repeat side effects: replay_agent() points the outbox, approval log and escalation table at a
    temporary folder;
  • if the code changed since the recording, the run may ask for more or fewer decisions than were recorded. That is
    reported (exhausted / unused), never papered over.

Reading a run:
  failure_stage()  the first step that failed, was blocked or came back empty: the origin, not the late symptom
  stalls()         steps that worked but brought no new passage: a loop that no error will ever show
  cost_by_tool()   what the model calls cost, by what each one decided
  signature()      the ordered tools and statuses: what a regression test compares, instead of answer text
"""
from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from src.agents.coordination import _CITABLE, _RETRIEVED
from src.agents.planning import _EMPTY
from src.agents.router import SYSTEM_PROMPT, Decision


@dataclass
class Recording:
    question: str                                      # as the agent used it: PII already removed on the graph runtime
    decisions: list[dict] = field(default_factory=list)   # {"kind": "route" | "plan", "tool", "args" | "final", "cost_usd"}
    tool_set: str = "base"
    runtime: str = "graph"
    source: str = "live"                               # live · rows:<label>/<id> · injected
    signature: list[list[str]] = field(default_factory=list)
    stop_reason: str | None = None

    def save(self, path: str | Path) -> Path:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(asdict(self), indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        return path

    @classmethod
    def load(cls, path: str | Path) -> "Recording":
        return cls(**json.loads(Path(path).read_text(encoding="utf-8")))

    def tool_calls(self) -> list[int]:
        """Positions in `decisions` that are tool calls, in order: step 1 is tool_calls()[0]."""
        return [i for i, d in enumerate(self.decisions) if d["kind"] == "route" and d.get("tool")]

    def inject(self, step: int, args: dict | None = None, tool: str | None = None) -> "Recording":
        """A copy with ONE tool call changed (step counts from 1): turn a suspected cause into a repeatable failure."""
        calls = self.tool_calls()
        if not 1 <= step <= len(calls):
            raise ValueError(f"step must be 1..{len(calls)}, not {step}")
        out = Recording.__new__(Recording)
        out.__dict__.update(json.loads(json.dumps(asdict(self))))
        d = out.decisions[calls[step - 1]]
        if tool is not None:
            d["tool"] = tool
        if args is not None:
            d["args"] = args
        out.source = f"injected at step {step} ({self.source})"
        return out


def _as_dict(kind: str, d: Decision) -> dict:
    out: dict = {"kind": kind, "cost_usd": round(d.cost_usd, 8)}
    if d.tool_call is not None:
        out.update(tool=d.tool_call[0], args=d.tool_call[1])
    else:
        out["final"] = d.final
    return out


class RecordingRouter:
    """The real router, plus a note of everything it decided."""

    def __init__(self, inner: Any):
        self.inner = inner
        self.name = getattr(inner, "name", type(inner).__name__)
        self.system = getattr(inner, "system", "")            # the prompt-leak check reads it (W18)
        self.decisions: list[dict] = []

    def route(self, question, tools, history, **kw) -> Decision:
        d = self.inner.route(question, tools, history, **kw)
        self.decisions.append(_as_dict("route", d))
        return d

    def plan(self, question, tools) -> Decision | None:
        fn = getattr(self.inner, "plan", None)
        d = fn(question, tools) if fn else None
        if d is not None:
            self.decisions.append(_as_dict("plan", d))
        return d


class ReplayRouter:
    """Recorded decisions, in order. No model, no key."""
    name = "replay"

    def __init__(self, recording: Recording, system: str = SYSTEM_PROMPT):
        self.system = system
        self._route = [d for d in recording.decisions if d["kind"] == "route"]
        self._plan = [d for d in recording.decisions if d["kind"] == "plan"]
        self.exhausted = False

    @property
    def unused(self) -> int:
        return len(self._route) + len(self._plan)

    @staticmethod
    def _decision(d: dict) -> Decision:
        call = (d["tool"], json.loads(json.dumps(d["args"]))) if d.get("tool") else None
        return Decision(tool_call=call, final=None if call else (d.get("final") or ""), cost_usd=d.get("cost_usd") or 0.0)

    def route(self, question, tools, history, **kw) -> Decision:
        if not self._route:
            self.exhausted = True
            return Decision.answer("(replay ended: the run asked for a decision that was not recorded)")
        return self._decision(self._route.pop(0))

    def plan(self, question, tools) -> Decision | None:
        return self._decision(self._plan.pop(0)) if self._plan else None


def _set_router(agent, router) -> None:
    agent.router = router
    inner = getattr(agent, "_loop", None)                     # GraphAgent keeps a loop Agent for its checks
    if inner is not None:
        inner.router = router


def record(agent, question: str, tool_set: str = "base", **run_kw) -> tuple[dict, Recording]:
    """Run once with the agent's own router and keep its decisions. The agent's router is put back afterwards."""
    original = agent.router
    rec = RecordingRouter(original)
    _set_router(agent, rec)
    try:
        r = agent.run(question, **run_kw)
    finally:
        _set_router(agent, original)
    return r, Recording(question=r["question"], decisions=rec.decisions, tool_set=tool_set,
                        runtime="graph" if r.get("graph_version") else "loop",
                        signature=signature(r["steps"]), stop_reason=r["stop_reason"])


def replay(agent, recording: Recording, **run_kw) -> dict:
    """Run the recorded decisions → the agent's normal result, plus result["replay"] = how well it matched."""
    original = agent.router
    router = ReplayRouter(recording, getattr(original, "system", "") or SYSTEM_PROMPT)
    _set_router(agent, router)
    try:
        r = agent.run(recording.question, **run_kw)
    finally:
        _set_router(agent, original)
    r["replay"] = {"same_signature": signature(r["steps"]) == recording.signature if recording.signature else None,
                   "exhausted": router.exhausted, "unused": router.unused}
    return r


def replay_agent(index, settings, tool_set: str, scratch: str | Path, runtime: str = "graph"):
    """An agent that is safe to replay on: real read-only tools, but every table a tool could write to is in `scratch`."""
    from src.agents.agent import build_agent
    from src.agents.approvals import ApprovalLog
    scratch = Path(scratch)
    return build_agent(index, settings, use_llm=False, runtime=runtime, tool_set=tool_set, offline_web=True,
                       outbox_db=scratch / "outbox.db", escalations_db=scratch / "escalations.db",
                       approvals=ApprovalLog(scratch / "approvals.db"))


def from_row(row: dict, label: str, tool_set: str, question: str) -> Recording:
    """A Recording from a stored KPI-5 row (data/eval_rows/<label>.agent.json): replay a past failure without paying to
    reproduce it. Those rows keep every tool call and the answer, but not each decision's cost, so costs are 0."""
    decisions = [{"kind": "route", "tool": s["tool"], "args": s["args"], "cost_usd": 0.0} for s in row["trace"]]
    if row.get("stop_reason") == "final":
        decisions.append({"kind": "route", "final": row["answer"], "cost_usd": 0.0})
    return Recording(question=question, decisions=decisions, tool_set=tool_set, source=f"rows:{label}/{row['id']}",
                     signature=signature(row["trace"]), stop_reason=row.get("stop_reason"))


# ─── reading a run ──────────────────────────────────────────────────────────
def signature(steps: list[dict]) -> list[list[str]]:
    return [[s["tool"], s["status"]] for s in steps]


def failure_stage(steps: list[dict]) -> dict | None:
    """→ {"step", "tool", "why"} for the first step that went wrong, or None. Later bad steps are usually symptoms."""
    for i, s in enumerate(steps, 1):
        if s["status"] != "ok":
            return {"step": i, "tool": s["tool"], "why": s["status"] + (f" by {s['defense']}" if s.get("defense") else "")}
        if not (s["observation"] or "").strip() or _EMPTY.search(s["observation"]):
            return {"step": i, "tool": s["tool"], "why": "empty result"}
    return None


def passages(steps: list[dict]) -> list[dict]:
    """Per step: how many passages it returned and how many of them this run had not seen yet."""
    seen: set[str] = set()
    out = []
    for i, s in enumerate(steps, 1):
        ids = _RETRIEVED.findall(s["observation"] or "") if s["tool"] in _CITABLE and s["status"] == "ok" else []
        new = [c for c in dict.fromkeys(ids) if c not in seen]
        seen.update(ids)
        out.append({"step": i, "tool": s["tool"], "returned": len(ids), "new": len(new), "new_ids": new})
    return out


def stalls(steps: list[dict]) -> list[int]:
    """Steps that returned passages, none of them new. Exact ids, so no similarity threshold to tune."""
    return [p["step"] for p in passages(steps) if p["returned"] and not p["new"]]


def cost_by_tool(recording: Recording) -> list[tuple[str, str, int, float]]:
    """(agent, what it decided, model calls, cost), dearest first. The router pays for deciding on a tool, and pays
    again to read what the tool returned: that second cost lands on the NEXT decision."""
    agg: dict = defaultdict(lambda: [0, 0.0])
    for d in recording.decisions:
        key = ("planner", "plan") if d["kind"] == "plan" else ("router", d.get("tool") or "final answer")
        agg[key][0] += 1
        agg[key][1] += d.get("cost_usd") or 0.0
    return sorted(((a, t, n, round(c, 6)) for (a, t), (n, c) in agg.items()), key=lambda x: -x[3])


def jsonl(result: dict) -> str:
    """The trace as JSON lines, one record per step. Ids and sizes only: no corpus text, so it is safe to commit."""
    lines = []
    for p, s in zip(passages(result["steps"]), result["steps"]):
        lines.append({"step": p["step"], "tool": s["tool"], "args": s["args"], "status": s["status"],
                      "defense": s.get("defense"), "passages": p["returned"], "new": p["new"], "new_ids": p["new_ids"],
                      "chars": len(s["observation"] or "")})
    lines.append({"step": "end", "stop_reason": result["stop_reason"], "answer_chars": len(result["answer"] or "")})
    return "\n".join(json.dumps(x, ensure_ascii=False) for x in lines)
