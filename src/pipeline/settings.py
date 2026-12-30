"""Typed configuration and run summary — Pydantic v2.

Two models with different roles:
  - Settings:    config for a run (validated at construction, so a bad value
                 such as batch_size=0 fails here, not deep inside the pipeline)
  - RunSummary:  what one run did (one row per execution, built at the end)
"""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, SecretStr, field_validator


def _openai_key_from_env() -> SecretStr | None:
    """OPENAI_API_KEY from the environment or .env. SecretStr: prints as ********** in logs."""
    from dotenv import load_dotenv
    load_dotenv()
    key = os.getenv("OPENAI_API_KEY")
    return SecretStr(key) if key else None


def _use_fake_from_env() -> bool:
    """PIPELINE_USE_FAKE=1/true/yes switches to the fake LLM (tests set it); default: real API."""
    return os.getenv("PIPELINE_USE_FAKE", "false").strip().lower() in {"1", "true", "yes"}


def _prompt_file_from_env() -> Path | None:
    """PIPELINE_SYSTEM_PROMPT_FILE=data/prompt-v2.txt selects the system prompt (W5); unset = none, as in W4."""
    value = os.getenv("PIPELINE_SYSTEM_PROMPT_FILE", "").strip()
    return Path(value) if value else None


def _rag_index_from_env() -> Path | None:
    """PIPELINE_RAG_INDEX=data/index/medium turns retrieval on (W6); unset = no retrieval, as in W5."""
    value = os.getenv("PIPELINE_RAG_INDEX", "").strip()
    return Path(value) if value else None


def _rag_k_from_env() -> int:
    return int(os.getenv("PIPELINE_RAG_K", "3"))


def _rag_neighbours_from_env() -> tuple[int, int]:
    """PIPELINE_RAG_NEIGHBOURS="1,2": chunks added before and after each hit (src/rag/neighbours.py).
    Default 1,2 (docs/kpi/task-success-snapshot.md); 0,0 = off."""
    value = os.getenv("PIPELINE_RAG_NEIGHBOURS", "").strip() or "1,2"
    try:
        before, after = (int(x) for x in value.split(","))
    except ValueError:
        raise ValueError(f'PIPELINE_RAG_NEIGHBOURS must be "before,after", for example "1,2"; got {value!r}') from None
    return before, after


def _retrieval_mode_from_env() -> str:
    """PIPELINE_RETRIEVAL (W9): dense | bm25 | hybrid | dense_rerank | hybrid_rerank. Default dense (W8)."""
    return os.getenv("PIPELINE_RETRIEVAL", "dense").strip() or "dense"


def _cache_enabled_from_env() -> bool:
    """PIPELINE_CACHE (W10): on (default) | off. The semantic cache in front of RAG (src/rag/cache.py)."""
    return os.getenv("PIPELINE_CACHE", "on").strip().lower() not in {"0", "off", "false", "no"}


def _cache_threshold_from_env() -> float:
    return float(os.getenv("PIPELINE_CACHE_THRESHOLD", "0.95"))


def _cache_guard_from_env() -> bool:
    """PIPELINE_CACHE_GUARD (W10): on (default) | off. Same digit-bearing identifiers required for a hit."""
    return os.getenv("PIPELINE_CACHE_GUARD", "on").strip().lower() not in {"0", "off", "false", "no"}


def _agent_runtime_from_env() -> str:
    """PIPELINE_AGENT_RUNTIME (W16): graph (default since the ADR 0007 switch rule passed: the LangGraph port,
    src/agents/graph.py) | loop (the W13-W15 for-loop, kept as the fallback)."""
    return os.getenv("PIPELINE_AGENT_RUNTIME", "graph").strip().lower()


def _agent_planner_from_env() -> str:
    """PIPELINE_AGENT_PLANNER (W17, graph runtime only): auto (default: plan only when the meta-decision sees ≥ 2
    tool intents) | always | off."""
    return os.getenv("PIPELINE_AGENT_PLANNER", "auto").strip().lower()


def _agent_tools_from_env() -> str:
    """PIPELINE_AGENT_TOOLS (W20): base (the five W13/W17 tools) | better (+ get_passage_context and
    escalate_to_human, src/agents/better_tools.py). The default follows the W20 rules (docs/kpi/wk20-rules.md)."""
    return os.getenv("PIPELINE_AGENT_TOOLS", "base").strip().lower()


def _cache_db_from_env() -> Path:
    return Path(os.getenv("PIPELINE_CACHE_DB", "").strip() or "data/cache.db")


class Settings(BaseModel):
    """Runtime configuration. Validated at construction."""

    questions_csv: Path  = Path("data/questions.csv")
    results_json:  Path  = Path("results.json")
    results_db:    Path  = Path("results.db")
    batch_size:    int   = Field(5,   gt=0, le=20)      # 0 < batch_size <= 20
    fail_rate:     float = Field(0.0, ge=0.0, le=1.0)   # 0.0 <= fail_rate <= 1.0
    model:         str   = "gpt-4o-mini"
    use_fake:      bool  = Field(default_factory=_use_fake_from_env)

    # W4 — fields the W4 pipeline reads (missing from the course Settings, which
    # made its real-API path crash with AttributeError).
    openai_api_key:  SecretStr | None = Field(default_factory=_openai_key_from_env)
    max_retries:     int   = Field(2, ge=0, le=5)        # 2 retries = 3 attempts, as in W2
    retry_delay_s:   float = Field(1.0, ge=0.0)          # backoff 1 s, then 2 s
    answers_db:      Path  = Path("data/answers.db")     # W4 answers table (not the W2 results.db)
    max_input_tokens: int  = Field(2000, gt=0)           # tiktoken guard: longer questions -> 422, no LLM call

    # W5 — versioned system prompt (data/prompt-v1.txt, prompt-v2.txt). Server-side only:
    # callers of the API can never supply or override it.
    system_prompt_file: Path | None = Field(default_factory=_prompt_file_from_env)

    # W6 — naive RAG. rag_index is a path prefix: <prefix>.npy + <prefix>.json (scripts/build_index.py).
    rag_index: Path | None = Field(default_factory=_rag_index_from_env)
    rag_k:     int         = Field(default_factory=_rag_k_from_env, ge=1, le=20)

    # Task success plan, step 2 — (before, after) chunks joined to each hit (src/rag/neighbours.py). (0, 0) = off.
    rag_neighbours: tuple[int, int] = Field(default_factory=_rag_neighbours_from_env, validate_default=True)

    @field_validator("rag_neighbours")
    @classmethod
    def _neighbours_in_range(cls, v: tuple[int, int]) -> tuple[int, int]:
        if not all(0 <= n <= 3 for n in v):
            raise ValueError(f"rag_neighbours must be 0 to 3 on each side, got {v}")
        return v

    # W9 — how chunks are found (src/rag/retrieval.py). Literal + validate_default: a typo in
    # PIPELINE_RETRIEVAL fails at start-up (pydantic skips validating default_factory values otherwise).
    retrieval_mode: Literal["dense", "bm25", "hybrid", "dense_rerank", "hybrid_rerank"] = Field(
        default_factory=_retrieval_mode_from_env, validate_default=True)

    # W10 — semantic cache (Layer 1). Only used when retrieval is on; data/cache.db is git-ignored.
    cache_enabled:   bool  = Field(default_factory=_cache_enabled_from_env)
    cache_threshold: float = Field(default_factory=_cache_threshold_from_env, ge=0.5, le=1.0,
                                   validate_default=True)
    cache_db:        Path  = Field(default_factory=_cache_db_from_env)
    cache_guard:     bool  = Field(default_factory=_cache_guard_from_env)   # identifier guard (src/rag/cache.py)

    # W16 — which runtime /agent uses (ADR 0007). Same tools, router, defenses and memory either way; the graph adds
    # the pii_check and cost_limit guardrails. Literal + validate_default: a typo fails at start-up.
    agent_runtime: Literal["loop", "graph"] = Field(default_factory=_agent_runtime_from_env, validate_default=True)
    # W17 — the planner's meta-decision (ADR 0008), graph runtime only. A typo fails at start-up.
    agent_planner: Literal["auto", "always", "off"] = Field(default_factory=_agent_planner_from_env,
                                                            validate_default=True)
    # W20 — which tool set the agent gets (ADR 0001 §27). A typo fails at start-up.
    agent_tools: Literal["base", "better"] = Field(default_factory=_agent_tools_from_env, validate_default=True)


    @property
    def prompt_version(self) -> str:
        """'v3.1' for data/prompt-v3.1.txt, 'v3' for prompt-v3.txt, 'v2' for prompt-v2.txt, … ; 'none' without a system prompt. One switch
        (PIPELINE_SYSTEM_PROMPT_FILE) selects both the system prompt and the matching RAG instruction (DR #2)."""
        if self.system_prompt_file is None:
            return "none"
        m = re.fullmatch(r"prompt-(v\d+(?:\.\d+)?)", self.system_prompt_file.stem)
        return m.group(1) if m else "custom"


class RunSummary(BaseModel):
    """One row per pipeline execution. Persisted to the ``runs`` table."""

    started_at:       float                              # time.time() at run start
    elapsed_seconds:  float = Field(ge=0.0)
    n_questions:      int   = Field(ge=0)
    n_succeeded:      int   = Field(ge=0)
    n_retries_total:  int   = Field(ge=0)
    total_cost_usd:   float = Field(ge=0.0)
    fail_rate:        float = Field(ge=0.0, le=1.0)
    use_fake:         bool
