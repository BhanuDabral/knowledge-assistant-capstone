"""src/agents/tools/base.py — the Tool contract (W13, course code verbatim + cost tracking).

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
"""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel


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

    def run(self, **kwargs: Any) -> str:
        raise NotImplementedError

    # ── validation + execution ────────────────────────────────────────────
    def call(self, arguments: dict[str, Any]) -> str:
        """Validate arguments against the schema, then run."""
        self.last_cost_usd = 0.0
        args = self.Args(**(arguments or {}))
        return self.run(**args.model_dump())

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
