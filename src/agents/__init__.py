"""src/agents — W13: the capstone becomes an agent (decide → call a tool → observe → answer).

    tools/       the four tools: search_documents (our RAG retrieval), query_sql (document metadata, read-only),
                 calculate (arithmetic, no eval), search_web (outside the corpus; offline fixtures by default)
    router.py    which tool next: StubRouter (offline, deterministic, for tests) or LLMRouter (OpenAI function calling)
    agent.py     the loop itself, framework-free (LangGraph arrives in W16)

Ported from the W13 course notebooks; the capstone changes and three bug fixes are listed in ADR 0004.
"""
