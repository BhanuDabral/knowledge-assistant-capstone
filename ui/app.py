"""ui/app.py — minimal Streamlit UI for the capstone.

Run with:
    streamlit run ui/app.py --server.port 8501

Assumes your FastAPI service is running on port 8000.

Two modes (W13):
  Ask (RAG)   POST /ask — the answer streams back, then the passages it was given (W6–W12, unchanged)
  Agent       POST /agent — the four-tool agent: which tool it picked, the arguments, what came back, the answer
W14: each agent step shows its status — ✓ ok · ⚠ degraded (the tool failed; answered without it) · ⛔ blocked
(a defense refused it) — plus why the loop stopped and any citation the guard removed.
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
               "permissioning, so a failing tool shows as ⚠ degraded or ⛔ blocked instead of crashing the answer.")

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
STOP_TEXT = {"final": "answered", "max_steps": "stopped at the step budget"}


def ask_agent(question: str) -> None:
    with st.spinner("The agent is choosing a tool…"):
        response = requests.post(f"{API}/agent", json={"question": question}, timeout=90)
    response.raise_for_status()
    r = response.json()
    st.markdown(r["answer"])
    stop = r.get("stop_reason", "max_steps" if r["stopped"] else "final")
    st.markdown(f"**Agent steps** · router `{r['router']}` · {len(r['steps'])} tool call(s) · "
                f"${r['cost_usd']:.5f} · {r['latency_s']:.2f} s · stop: {STOP_TEXT.get(stop, stop)}")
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
            ask_agent(question)
    except requests.exceptions.ConnectionError:
        st.error("Cannot reach the API. Is uvicorn running on port 8000?")
    except requests.exceptions.HTTPError as e:
        st.error(f"API error: {e}")
    except requests.exceptions.Timeout:
        st.error("Request timed out.")
