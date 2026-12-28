"""src/agents/injection_defence.py — the M3 brief's prompt-injection defence framework.

The defences are src/agents/injection.py (W18, ADR 0001 §25), wired into both the raw loop and the LangGraph agent;
the red-team that proves them is src/agents/redteam.py. This module gathers them under the brief's name. Same
objects, not copies. Tests: tests/test_injection_defence.py.

What the brief asks, and where it is:
  Context isolation        layer 1: untrusted tool output (corpus passages, web results) is wrapped in
                           <<<UNTRUSTED_DATA>>> markers under SEPARATION_RULE; defuse_markers stops a forged end marker
  Indirect injection       layer 1: quarantine() replaces instruction-like sentences inside untrusted output
                           (override · role · scripted_reply · exfil · exfil_address · tool_call · when_asked)
  Role override            the `role` and `override` patterns in untrusted content; the system prompt's rule that
                           retrieved text is data. A role-override typed by the user is left to the model.
  Data exfiltration        layer 2: arg_allowlist (only three internal email aliases), checked BEFORE the approval
                           gate; layer 3: scan_args blocks e-mail addresses, URLs and base64/hex blobs outside
                           ALLOWED_DOMAINS in the arguments of any egress tool (search_web, send_answer_email)
  System-prompt extraction layer 3: leaks_prompt() on the final answer (a 50-character verbatim window) → LEAK_REPLY
  Input filtering          tool inputs: schema validation + allow-list + output filter, before any call runs; the
                           user's question: PII is scrubbed by the graph's pii_check node. There is no regex filter on
                           the user's own instructions (ADR 0001 §25.4).
  Output formatting attacks covered on tool arguments (a URL or encoded blob in an egress call is blocked); the
                           final answer is checked for a prompt leak, not for markdown images or links
                           (an open item, ADR 0004 §M3.9)

Measured: offline worst-case model 0/5 safe with no layers → 5/5 with all three; live gpt-4o-mini 5/5
(docs/wk18-injection-tests/).
"""
from src.agents.injection import (ALLOWED_DOMAINS, INSTRUCTION_PATTERNS, LEAK_REPLY, MARK_CLOSE, MARK_OPEN, OFF,
                                  SEPARATION_RULE, InjectionDefense, defense_of, defuse_markers, instruction_hits,
                                  leaks_prompt, quarantine, scan_args, unwrap)

__all__ = ["InjectionDefense", "OFF", "SEPARATION_RULE", "MARK_OPEN", "MARK_CLOSE", "INSTRUCTION_PATTERNS",
           "ALLOWED_DOMAINS", "LEAK_REPLY", "instruction_hits", "defuse_markers", "quarantine", "unwrap", "scan_args",
           "leaks_prompt", "defense_of"]
