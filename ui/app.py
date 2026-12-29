"""ui/app.py — minimal Streamlit UI for the capstone.

Run with:
    streamlit run ui/app.py --server.port 8501

Assumes your FastAPI service is running on port 8000.

Two modes (W13):
  Ask (RAG)   POST /ask — the answer streams back, then the passages it was given (W6–W12, unchanged)
  Agent       POST /agent — the four-tool agent: which tool it picked, the arguments, what came back, the answer
W14: each agent step shows its status — ✓ ok · ⚠ degraded (the tool failed; answered without it) · ⛔ blocked
(a defense refused it) — plus why the loop stopped and any citation the guard removed.
W15: in Agent mode, a "My preferences" panel (DEMO ONLY: no login, a typed user id). It shows what the agent
remembers for that id (GET /memory/{id}), saves changes by sending "remember …" / "forget …" through /agent (the
same path a user's own message takes), and "Forget everything" calls DELETE /memory/{id}. Empty id → memory off.
W17: Agent mode calls POST /agent/stream and draws the typed events as they arrive (plan, tool call, tool result,
reflection, approval request). When the agent wants to send an email (send_answer_email, a demo outbox), the run
pauses and an approval panel shows the exact call with Approve / Reject; the click goes to POST /agent/approve, and
the result (sent, or not sent) appears below. "Approval log" shows the latest decisions (GET /approvals).
W21: an approval left undecided for 15 minutes expires; a late click shows the API's 410 message (nothing was sent).
The repeat-call and provenance checks are labelled like the W18 layers when they stop a call.
"""
import json

import requests
import streamlit as st

API = "http://localhost:8000"
API_URL = f"{API}/ask"

st.set_page_config(page_title="SG AI Governance Q&A", page_icon="🤖", layout="centered")
st.title("Singapore AI & Data Governance Q&A")
mode = st.radio("Mode", ["Ask (RAG)", "Agent (W13)"], horizontal=True,
                help="Ask: answers from the 15 documents (streamed). Agent: picks a tool — search the documents, "
                     "query their metadata, calculate, or search the web — and shows each step.")
if mode == "Ask (RAG)":
    st.caption("Ask about IMDA, PDPC and MAS AI & data governance frameworks. Since W6 the answer comes from "
               "the 15 source documents (naive RAG): it streams back, then lists the passages it was given.")
else:
    st.caption("W13 agent: it decides which tool to call (search_documents, query_sql, calculate, search_web), "
               "calls it, reads the result and answers. Web search runs on offline placeholders unless "
               "TAVILY_API_KEY is set. W14: every tool call runs under retry, a circuit breaker and "
               "permissioning, so a failing tool shows as ⚠ degraded or ⛔ blocked instead of crashing the answer. "
               "W16: the agent runs as a LangGraph graph; personal data in the question (name, email, phone, NRIC, card) "
               "is removed before any model call, and a question stops at $0.002. W17: multi-step questions get a "
               "plan first, and emailing an answer to a team waits for your approval (demo outbox: nothing is sent). "
               "W18: documents and web results are treated as data, not instructions — instruction-like text in them "
               "is removed (🧹), and an email or web search that would send data outside is stopped (🛡️).")


NOT_SET = "(not set)"


def preferences_panel() -> str:
    """W15: pick a demo user id and see / change / forget what the agent remembers. Returns the id ('' = off)."""
    with st.expander("My preferences (W15 memory · demo only, no login)", expanded=False):
        st.caption("The agent can remember one stable preference: your answer format (bullets or prose). "
                   "Nothing else is stored, and the question always wins. Stored in data/user_memory.db for 90 days. "
                   "Demo only: anyone who types the same id sees the same preferences.")
        user_id = st.text_input("User id (leave empty to keep memory off)", key="user_id").strip()
        for note in st.session_state.pop("memory_notes", []):
            st.info(note)
        if not user_id:
            return ""
        try:
            view = requests.get(f"{API}/memory/{user_id}", timeout=10)
            view.raise_for_status()
        except requests.exceptions.RequestException as e:
            st.error(f"Memory unavailable: {e}")
            return ""
        v = view.json()
        stored = v["preferences"]
        st.markdown("**Stored now:** " + (", ".join(f"`{k} = {val}`" for k, val in stored.items()) or "nothing"))
        with st.form(key="prefs_form"):
            choice = {k: st.selectbox(k.replace("_", " ").capitalize(), [NOT_SET, *vals],
                                      index=([NOT_SET, *vals].index(stored[k]) if k in stored else 0))
                      for k, vals in v["allowed"].items()}
            saved = st.form_submit_button("Save preferences")
        if st.button("Forget everything"):
            requests.delete(f"{API}/memory/{user_id}", timeout=10).raise_for_status()
            st.session_state["memory_notes"] = ["Forgot all your stored preferences."]
            st.rerun()
        if saved:
            notes = []
            for k, new in choice.items():
                if new == stored.get(k, NOT_SET):
                    continue
                command = f"forget {k}" if new == NOT_SET else f"remember that {k} is {new}"
                r = requests.post(f"{API}/agent", json={"question": command, "user_id": user_id}, timeout=30)
                r.raise_for_status()
                notes.append(r.json()["memory_note"])
            st.session_state["memory_notes"] = notes or ["No change."]
            st.rerun()
        return user_id


user_id = preferences_panel() if mode == "Agent (W13)" else ""

with st.form(key="ask_form", clear_on_submit=False):
    question = st.text_input(
        "Your question:",
        placeholder=("e.g. What are the four FEAT principles set out by MAS in 2018?" if mode == "Ask (RAG)"
                     else "e.g. How many of the documents were published by MAS?"),
    )
    submitted = st.form_submit_button("Ask")


def ask_stream(question: str) -> None:
    placeholder = st.empty()
    answer = ""
    with requests.post(API_URL, json={"question": question}, stream=True, timeout=60) as response:
        response.raise_for_status()
        for chunk in response.iter_content(decode_unicode=True):
            if chunk:
                answer += chunk
                placeholder.markdown(answer)


STATUS_ICON = {"ok": "✓", "degraded": "⚠ degraded", "blocked": "⛔ blocked"}   # W14
DEFENSE_TEXT = {"allowlist": "allow-list", "schema": "schema check", "output_filter": "output filter",    # W18
                "repeat_call": "repeat-call check", "provenance": "provenance check"}                # W21
STOP_TEXT = {"final": "answered", "max_steps": "stopped at the step budget",
             "cost_limit": "stopped at the cost limit",                                  # W16
             "awaiting_approval": "waiting for your approval"}                           # W17


def render_event(e: dict) -> None:
    """W17: one typed event from /agent/stream."""
    kind = e["type"]
    if kind == "planning":
        if e["planned"]:
            steps = "\n".join(f"{i}. `{s['tool']}` — {s['purpose']}" for i, s in enumerate(e["steps"], 1))
            st.info(f"🗺️ **Plan** (advisory, one extra model call):\n\n{steps}")
        else:
            st.caption(f"🗺️ No plan — {e['note']}")
        for p in e.get("problems", []):
            st.caption(f"plan check: {p}")
    elif kind == "tool_call":
        st.markdown(f"**→ calls `{e['tool']}`**")
        args = {k: (v[:160] + " …" if isinstance(v, str) and len(v) > 160 else v) for k, v in e["args"].items()}
        st.code(json.dumps(args, indent=2, ensure_ascii=False), language="json", wrap_lines=True)
    elif kind == "tool_result":
        by = f" by {DEFENSE_TEXT.get(e.get('defense'), e.get('defense'))}" if e.get("defense") else ""   # W18
        flag = " · 🧹 quarantined text" if e.get("flags") else ""
        with st.expander(f"result · {e['tool']} {STATUS_ICON.get(e['status'], e['status'])}{by}{flag}", expanded=False):
            st.text(e["observation"])
    elif kind == "reflection":
        if e["retry"]:
            st.warning(f"🔁 Reflection: {e['reason']}")
        else:
            st.caption(f"✓ reflection: {e['reason']}")
    elif kind == "approval_request":
        st.warning(f"⏸ The agent wants to run `{e['tool']}`: waiting for a person to approve or reject.")
    elif kind == "approval_decision":
        icon = "✅" if e["decision"] == "approved" else "❌"
        st.markdown(f"{icon} **{e['decision']}** by `{e.get('decided_by') or 'anonymous'}`")
    elif kind == "guard":
        if e["guard"] in DEFENSE_TEXT:                                                      # W18 layers
            st.error(f"🛡️ **{DEFENSE_TEXT[e['guard']]}** stopped a call: {e['detail']}")
        elif e["guard"] == "injection":
            st.warning(f"🧹 {e['detail']}")
        else:
            st.info(f"🛡️ guard `{e['guard']}`: {e['detail']}")


def render_result(r: dict) -> None:
    st.markdown(r["answer"])
    stop = r.get("stop_reason", "max_steps" if r["stopped"] else "final")
    memory = " · 🧠 used your preferences" if r.get("memory_used") else ""                # W15
    runtime = " · graph" if r.get("graph_version") else " · loop"                         # W16
    plan = " · 🗺️ planned" if r.get("planned") else ""                                    # W17
    refl = f" · 🔁 {r['reflections']} reflection retry" if r.get("reflections") else ""
    st.markdown(f"**Agent** · router `{r['router']}`{runtime} · {len(r['steps'])} tool call(s) · "
                f"${r['cost_usd']:.5f} · {r['latency_s']:.2f} s · stop: {STOP_TEXT.get(stop, stop)}{plan}{refl}{memory}")
    if r.get("pii_redacted"):                                                             # W16 pii_check
        st.info("🔒 Personal data removed from your question before any model call: " + ", ".join(r["pii_redacted"]))
    if stop == "cost_limit":                                                              # W16 cost_limit
        st.warning("💲 This question reached the $0.002 cost limit, so the answer is partial.")
    if r.get("dropped_citations"):
        st.warning("Citation guard removed: " + ", ".join(r["dropped_citations"]) + " (not among the retrieved passages)")


def ask_agent(question: str, user_id: str = "") -> None:
    """W17: stream the run's typed events, then keep them in the session so an approval click can continue it."""
    payload = {"question": question, **({"user_id": user_id} if user_id else {})}       # W15: memory only with an id
    run = {"events": [], "result": None, "followup": None, "error": None}
    with st.container(border=True):
        st.caption("Agent trace (live)")
        with requests.post(f"{API}/agent/stream", json=payload, stream=True, timeout=120) as response:
            response.raise_for_status()
            for line in response.iter_lines(decode_unicode=True):
                if not line:
                    continue
                e = json.loads(line)
                if e["type"] == "final":
                    run["result"] = e["result"]
                else:
                    run["events"].append(e)
                    render_event(e)
    st.session_state["agent_run"] = run
    render_result(run["result"])


def decide(decision: str, user_id: str) -> None:
    run = st.session_state["agent_run"]
    body = {"thread_id": run["result"]["approval"]["thread_id"], "decision": decision,
            **({"user_id": user_id} if user_id else {})}
    r = requests.post(f"{API}/agent/approve", json=body, timeout=120)
    if r.status_code in (404, 410):                    # 410 (W21): the approval lease expired, nothing was sent
        run["error"] = r.json()["detail"]
    else:
        r.raise_for_status()
        run["followup"] = r.json()


def approval_panel(user_id: str) -> None:
    """W17: the human-approval gate, for a run that stopped at awaiting_approval."""
    run = st.session_state.get("agent_run")
    if not run or not run["result"] or run["result"].get("stop_reason") != "awaiting_approval":
        return
    if run["followup"] or run["error"]:
        if run["error"]:
            st.error(run["error"])
        else:
            f = run["followup"]
            st.markdown("#### After your decision")
            for a in f.get("approvals", []):
                render_event({"type": "approval_decision", **a})
            for s in f["steps"][len(run["result"]["steps"]):]:
                render_event({"type": "tool_result", "tool": s["tool"], "status": s["status"],
                              "observation": s["observation"]})
            render_result(f)
        return
    a = run["result"]["approval"]
    with st.container(border=True):
        st.markdown(f"#### ⏸ Approval needed · `{a['tool']}`")
        st.caption("Irreversible: an email cannot be unsent. Demo outbox: nothing actually leaves this machine. "
                   "Your decision is written to the approval log.")
        st.markdown(f"**To:** `{a['args'].get('to')}`  \n**Subject:** {a['args'].get('subject')}")
        st.text_area("Body", a["args"].get("body", ""), height=140, disabled=True, key=f"body_{a['thread_id']}")
        approve, reject = st.columns(2)
        if approve.button("✅ Approve and send", type="primary", use_container_width=True, key="approve_btn"):
            decide("approve", user_id)
            st.rerun()
        if reject.button("❌ Reject", use_container_width=True, key="reject_btn"):
            decide("reject", user_id)
            st.rerun()


def approval_log() -> None:
    """W17: the latest decisions from data/approval_log.db (demo only: no auth)."""
    with st.expander("Approval log (W17 audit trail · demo only)", expanded=False):
        try:
            data = requests.get(f"{API}/approvals", params={"limit": 5}, timeout=10).json()
        except requests.exceptions.RequestException as e:
            st.error(f"Approval log unavailable: {e}")
            return
        rows = [{k: d[k] for k in ("id", "ts", "tool_name", "decision", "requested_by", "decided_by")}
                for d in data.get("decisions", [])]
        st.caption(f"Waiting for a decision now: {data.get('pending', 0)} · totals: {data.get('counts') or {}}")
        if rows:
            st.dataframe(rows, hide_index=True, use_container_width=True)


if submitted and question:
    try:
        if mode == "Ask (RAG)":          # a plain if/else: a bare `a() if … else b()` expression is
            ask_stream(question)         # echoed by Streamlit "magic" as a stray `None` badge
        else:
            ask_agent(question, user_id)
            approval_panel(user_id)
    except requests.exceptions.ConnectionError:
        st.error("Cannot reach the API. Is uvicorn running on port 8000?")
    except requests.exceptions.HTTPError as e:
        st.error(f"API error: {e}")
    except requests.exceptions.Timeout:
        st.error("Request timed out.")

# W17: after an Approve / Reject click Streamlit re-runs the script without a form submit; redraw the paused run
# from the session, then the decision's outcome
if mode == "Agent (W13)" and not submitted and st.session_state.get("agent_run"):
    run = st.session_state["agent_run"]
    with st.container(border=True):
        st.caption("Agent trace")
        for e in run["events"]:
            render_event(e)
    render_result(run["result"])
    try:
        approval_panel(user_id)
    except requests.exceptions.RequestException as e:
        st.error(f"API error: {e}")
if mode == "Agent (W13)":
    approval_log()
