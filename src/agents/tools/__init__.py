"""src/agents/tools — the four W13 tools, plus W17's one side-effecting tool (send_answer_email, a demo outbox
behind the human-approval gate). Each sets the four principles: name, typed schema, model-facing description,
declared idempotency (scripts/tool_clinic.py lints them)."""
from src.agents.tools.base import Tool
from src.agents.tools.calculate import CalculateTool
from src.agents.tools.query_sql import QuerySqlTool, is_read_only
from src.agents.tools.search_documents import SearchDocumentsTool
from src.agents.tools.search_web import SearchWebTool
from src.agents.tools.send_answer_email import SendAnswerEmailTool

__all__ = ["Tool", "CalculateTool", "QuerySqlTool", "SearchDocumentsTool", "SearchWebTool", "SendAnswerEmailTool",
           "is_read_only"]
