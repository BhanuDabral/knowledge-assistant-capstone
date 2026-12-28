"""src/agents/toolkit/base.py — the Tool contract (W13, course code verbatim + cost tracking).

A tool an LLM can call reliably is four things done well (the W13 principles):
  1. a good NAME       — a verb, specific, snake_case
  2. a typed SCHEMA    — a Pydantic model: required fields, sensible defaults
  3. a DESCRIPTION     — written for the *model*, saying WHEN to use the tool (and when not)
  4. IDEMPOTENCY        — declared, so the loop knows if a retry is safe

Every tool subclasses `Tool`, sets those four, and implements `run`. The same definition exports to both
OpenAI function-calling and Anthropic tool-use schemas.

Capstone addition: `last_cost_usd`, set by a tool that spends money (search_documents embeds the query),
so the agent can add tool costs to the answer's cost (KPI 6).

W18 (prompt-injection defenses, src/agents/injection.py) reads three more declarations from the contract, so a new
tool is defended by what it says it is, not by a hard-coded name list:
  untrusted_output  its result carries text nobody on our side wrote (corpus passages, web pages) → separation
  egress            its arguments leave the machine or reach people (a search API, an email) → output filter
  arg_allowlist     {argument: allowed values} for a write/external tool → allow-list, checked before approval

M3 (2026-12-28): typed OUTPUTS as well as inputs. Each tool declares an `Output` Pydantic model and fills
`last_output` on every run. The text `run()` returns is unchanged: it is still what the model reads, so behaviour
does not move. `invoke()` wraps one call in a `ToolResult` envelope: validated input, typed output, and a
structured error (validation · permanent · transient · timeout) instead of an exception. `timeout_s` is the
per-attempt wall-clock limit the DefensePolicy applies (src/agents/defenses.py).
"""
from __future__ import annotations

import time
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError

ErrorType = Literal["validation", "permanent", "transient", "timeout"]


class ToolResult(BaseModel):
    """The structured envelope for one tool call (M3): what ran, what came back, or why it failed."""
    tool: str
    ok: bool
    text: str = Field("", description="What the model reads: the tool's text, or the error message.")
    data: dict | None = Field(None, description="The tool's typed Output, as a dict (None on failure).")
    error_type: ErrorType | None = None
    error: str | None = None
    cost_usd: float = 0.0
    duration_s: float = 0.0


class Tool:
    name: str = ""
    description: str = ""
    Args: type[BaseModel] = BaseModel
    idempotent: bool = True          # is calling this twice with the same args safe?
    has_side_effects: bool = False   # does it change external state?
    last_cost_usd: float = 0.0       # cost of the most recent call (capstone)
    untrusted_output: bool = False   # W18: result text is data from outside → separation markers + quarantine
    egress: bool = False             # W18: arguments leave the machine / reach people → output filter
    arg_allowlist: dict[str, tuple] = {}   # W18: allowed values for risky arguments → allow-list
    Output: type[BaseModel] | None = None  # M3: the typed result each run fills in
    last_output: BaseModel | None = None   # M3: Output of the most recent call (None if it failed)
    timeout_s: float | None = 20.0         # M3: per-attempt wall-clock limit (DefensePolicy; idempotent tools only)

    def run(self, **kwargs: Any) -> str:
        raise NotImplementedError

    # ── validation + execution ────────────────────────────────────────────
    def call(self, arguments: dict[str, Any]) -> str:
        """Validate arguments against the schema, then run."""
        self.last_cost_usd = 0.0
        self.last_output = None
        args = self.Args(**(arguments or {}))
        return self.run(**args.model_dump())

    def invoke(self, arguments: dict[str, Any]) -> ToolResult:
        """One call → a ToolResult. Never raises: bad input, typed failures and anything unexpected come back as a
        structured error. (The agent loop uses call() under the DefensePolicy, which needs the exceptions to decide
        on retries; invoke() is the typed interface for everything else, and for the tests.)"""
        from src.agents.defenses import PermanentError, TransientError   # local: defenses imports nothing from here
        t0 = time.monotonic()
        try:
            text = self.call(arguments)
        except ValidationError as e:
            return self._failed("validation", "; ".join(f"{'.'.join(map(str, x['loc'])) or 'input'}: {x['msg']}"
                                                         for x in e.errors()), t0)
        except TimeoutError as e:
            return self._failed("timeout", str(e) or "timed out", t0)
        except (TransientError, ConnectionError) as e:
            return self._failed("transient", str(e), t0)
        except (PermanentError, Exception) as e:  # noqa: BLE001 - unknown failures are not retried blindly (W14)
            return self._failed("permanent", " ".join(str(e).split()) or type(e).__name__, t0)
        data = self.last_output.model_dump() if self.last_output is not None else None
        return ToolResult(tool=self.name, ok=not self.reports_error(text), text=text, data=data,
                          error_type=None if not self.reports_error(text) else "permanent",
                          error=text if self.reports_error(text) else None,
                          cost_usd=self.last_cost_usd, duration_s=round(time.monotonic() - t0, 4))

    def reports_error(self, text: str) -> bool:
        """Errors some tools report as text, the course's way (e.g. 'calculate error: …', 'query_sql DENIED: …')."""
        return text.startswith((f"{self.name} error", f"{self.name} DENIED"))

    def _failed(self, kind: ErrorType, message: str, t0: float) -> ToolResult:
        return ToolResult(tool=self.name, ok=False, text=f"{self.name} {kind} error: {message}", error_type=kind,
                          error=message, cost_usd=self.last_cost_usd, duration_s=round(time.monotonic() - t0, 4))

    # ── provider schema exports ───────────────────────────────────────────
    def parameters_schema(self) -> dict:
        return self.Args.model_json_schema()

    def openai_schema(self) -> dict:
        return {"type": "function",
                "function": {"name": self.name,
                             "description": self.description,
                             "parameters": self.parameters_schema()}}

    def anthropic_schema(self) -> dict:
        return {"name": self.name,
                "description": self.description,
                "input_schema": self.parameters_schema()}
