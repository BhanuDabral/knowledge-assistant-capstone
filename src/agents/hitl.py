"""src/agents/hitl.py — the M3 brief's human-in-the-loop approval gate.

The gate is the LangGraph agent's `approval` node (src/agents/graph.py, W17): a side-effecting tool call pauses the
graph with interrupt(); a person approves or rejects that exact call through POST /agent/approve; the graph resumes
from its checkpoint. Every decision is written to the approval audit log (src/agents/approvals.py). This module
gathers them under the brief's name. Same objects, not copies (tests/test_m3_layout.py). Design: ADR 0008.

  What needs approval      any tool whose contract says has_side_effects (today: send_answer_email). Read-only
                           tools never pause.
  Before the gate          W18: the allow-list and the output filter run first, so an injected or malformed call is
                           blocked and never shown to a person (ADR 0001 §25, fix C1)
  Approve / reject         GraphAgent.resume(thread_id, "approve" | "reject", decided_by) → the call runs once, or
                           not at all (a rejected email is not sent; nothing is retried)
  Pending + audit          GraphAgent.pending(); ApprovalLog.record / rows / counts (data/approval_log.db, git-ignored);
                           GET /approvals
  Streaming                GraphAgent.stream_events / resume_events emit an `approval` event when the graph pauses
"""
from src.agents.approvals import APPROVAL_DB, ApprovalLog
from src.agents.graph import GraphAgent, build_graph_agent, parse_decision
from src.agents.toolkit.send_answer_email import RECIPIENTS, SendAnswerEmailTool

__all__ = ["ApprovalLog", "APPROVAL_DB", "GraphAgent", "build_graph_agent", "parse_decision", "SendAnswerEmailTool",
           "RECIPIENTS"]
