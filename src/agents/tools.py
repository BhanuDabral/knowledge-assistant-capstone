"""src/agents/tools.py — the M3 brief's tool-integration layer: one import point for every agent tool.

The tools were built week by week in the src/agents/toolkit/ package (W13 four tools, W17 send_answer_email); this
module gathers them under the brief's name. Same objects, not copies (tests/test_m3_layout.py).

What the brief asks of the layer, and where it is:
  Tools (≥ 3)              search_documents, query_sql, calculate (W13 core) + search_web (W13) + send_answer_email (W17)
                           + get_passage_context, escalate_to_human (W20, src/agents/better_tools.py, PIPELINE_AGENT_TOOLS=better)
  ≥ 2 non-LLM tools        none of the five calls a chat model: query_sql (SQLite), calculate (an AST evaluator),
                           search_web (Tavily or offline fixtures), send_answer_email (a demo outbox);
                           search_documents calls an embedding model and Qdrant
  Pydantic schemas         inputs: each tool's `Args` model (validated in Tool.call); outputs: each tool's `Output`
                           model (Tool.last_output) and the ToolResult envelope (Tool.invoke) — M3
  Input validation         Args models: types, ranges (k 1–8), Literal enums (publisher, email recipient), lengths;
                           query_sql's read-only rails (is_read_only + a SQLite authorizer + a read-only connection)
  Idempotent behaviour     declared per tool (`idempotent`): the four readers are idempotent and retried on
                           transient errors; send_answer_email is not, so it is never retried (DefensePolicy, P4)
  Structured errors        Tool.invoke → ToolResult(error_type = validation · permanent · transient · timeout);
                           in the loop, DefensePolicy returns (observation, status ∈ ok · degraded · blocked)
  Descriptions             each tool's `description`, written for the model: when to use it AND when not to;
                           exported as OpenAI / Anthropic schemas (openai_schema, anthropic_schema); catalogue() lists them
"""
from src.agents.agent import default_tools
from src.agents.toolkit import (CalculateTool, QuerySqlTool, SearchDocumentsTool, SearchWebTool,
                                SendAnswerEmailTool, Tool, is_read_only)
from src.agents.toolkit.base import ErrorType, ToolResult
from src.agents.toolkit.calculate import CalculateArgs, CalculateOutput
from src.agents.toolkit.query_sql import QuerySqlArgs, QuerySqlOutput
from src.agents.toolkit.search_documents import Passage, SearchDocumentsArgs, SearchDocumentsOutput
from src.agents.toolkit.search_web import SearchWebArgs, SearchWebOutput, WebResult
from src.agents.toolkit.send_answer_email import RECIPIENTS, SendAnswerEmailArgs, SendAnswerEmailOutput

from src.agents.better_tools import (BETTER_TOOL_CLASSES, EscalateToHumanArgs, EscalateToHumanOutput,  # noqa: E402
                                     EscalateToHumanTool, GetPassageContextArgs, GetPassageContextOutput,
                                     GetPassageContextTool)

TOOL_CLASSES = (SearchDocumentsTool, QuerySqlTool, CalculateTool, SearchWebTool, SendAnswerEmailTool)
ALL_TOOL_CLASSES = TOOL_CLASSES + BETTER_TOOL_CLASSES                 # W20: + the two PIPELINE_AGENT_TOOLS=better adds
CORE_TOOLS = ("search_documents", "query_sql", "calculate")          # the three the DR #3 one-pager describes
NON_LLM_TOOLS = ("query_sql", "calculate", "search_web", "send_answer_email")


def catalogue() -> list[dict]:
    """What the model is told about each tool, plus the contract flags the loop reads (W20: all seven)."""
    return [{"name": c.name, "description": c.description, "idempotent": c.idempotent,
             "has_side_effects": c.has_side_effects, "untrusted_output": c.untrusted_output, "egress": c.egress,
             "input_schema": c.Args.model_json_schema(), "output_schema": c.Output.model_json_schema()}
            for c in ALL_TOOL_CLASSES]


__all__ = ["Tool", "ToolResult", "ErrorType", "TOOL_CLASSES", "CORE_TOOLS", "NON_LLM_TOOLS", "catalogue",
           "default_tools", "SearchDocumentsTool", "SearchDocumentsArgs", "SearchDocumentsOutput", "Passage",
           "QuerySqlTool", "QuerySqlArgs", "QuerySqlOutput", "is_read_only", "CalculateTool", "CalculateArgs",
           "CalculateOutput", "SearchWebTool", "SearchWebArgs", "SearchWebOutput", "WebResult",
           "SendAnswerEmailTool", "SendAnswerEmailArgs", "SendAnswerEmailOutput", "RECIPIENTS",
           "ALL_TOOL_CLASSES", "BETTER_TOOL_CLASSES", "GetPassageContextTool", "GetPassageContextArgs",
           "GetPassageContextOutput", "EscalateToHumanTool", "EscalateToHumanArgs", "EscalateToHumanOutput"]
