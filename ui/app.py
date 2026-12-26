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
               "is removed before any model call, and a question stops at $0.002.")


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
STOP_TEXT = {"final": "answered", "max_steps": "stopped at the step budget",
             "cost_limit": "stopped at the cost limit"}                                  # W16


def ask_agent(question: str, user_id: str = "") -> None:
    payload = {"question": question, **({"user_id": user_id} if user_id else {})}       # W15: memory only with an id
    with st.spinner("The agent is choosing a tool…"):
        response = requests.post(f"{API}/agent", json=payload, timeout=90)
    response.raise_for_status()
    r = response.json()
    st.markdown(r["answer"])
    stop = r.get("stop_reason", "max_steps" if r["stopped"] else "final")
    memory = " · 🧠 used your preferences" if r.get("memory_used") else ""                # W15
    runtime = " · graph" if r.get("graph_version") else " · loop"                         # W16
    st.markdown(f"**Agent steps** · router `{r['router']}`{runtime} · {len(r['steps'])} tool call(s) · "
                f"${r['cost_usd']:.5f} · {r['latency_s']:.2f} s · stop: {STOP_TEXT.get(stop, stop)}{memory}")
    if r.get("pii_redacted"):                                                             # W16 pii_check
        st.info("🔒 Personal data removed from your question before any model call: " + ", ".join(r["pii_redacted"]))
    if stop == "cost_limit":                                                              # W16 cost_limit
        st.warning("💲 This question reached the $0.002 cost limit, so the answer is partial.")
    if r.get("dropped_citations"):
        st.warning("Citation guard removed: " + ", ".join(r["dropped_citations"]) + " (not among the retrieved passages)")
    for i, s in enumerate(r["steps"], 1):
        status = s.get("status", "ok" if s["ok"] else "degraded")
        with st.expander(f"{i}. {s['tool']} {STATUS_ICON.get(status, status)}", expanded=True):
            st.code(json.dumps(s["args"], indent=2, ensure_ascii=False), language="json", wrap_lines=True)
            st.text(s["observation"])


if submitted and question:
    try:
        if mode == "Ask (RAG)":          # a plain if/else: a bare `a() if … else b()` expression is
            ask_stream(question)         # echoed by Streamlit "magic" as a stray `None` badge
        else:
            ask_agent(question, user_id)
    except requests.exceptions.ConnectionError:
        st.error("Cannot reach the API. Is uvicorn running on port 8000?")
    except requests.exceptions.HTTPError as e:
        st.error(f"API error: {e}")
    except requests.exceptions.Timeout:
        st.error("Request timed out.")
