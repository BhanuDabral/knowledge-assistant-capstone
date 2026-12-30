"""scripts/run_ragas_eval.py — W11: the golden set through RAGAS + the 8-KPI dashboard, eval as code.

Three steps, two Python environments (ragas must not touch the app's venv; requirements-eval.txt):

    # 1. answers  (app venv, ~$0.004): the 20 golden questions through rag_answer, cache bypassed
    .venv/bin/python scripts/run_ragas_eval.py rows   --label wk11-live-1
    # 2. RAGAS    (eval venv, ~$0.5 with the gpt-4o judge): the four metrics on those rows
    ../.venvs/ragas-eval/bin/python scripts/run_ragas_eval.py score --label wk11-live-1
    # 3. report   (app venv, ~$0.1): W5 judge -> task success, 8 KPIs, data/answers.db, docs/eval/runs/<label>.md
    .venv/bin/python scripts/run_ragas_eval.py report --label wk11-live-1

    # two runs -> run-to-run noise -> baseline-anchored thresholds (eval/thresholds.json with --write)
    .venv/bin/python scripts/run_ragas_eval.py compare --labels wk11-live-1 wk11-live-2 [--write]

    # cache split (W10 payoff): golden questions cached, then the 20 paraphrases asked with the cache on
    .venv/bin/python scripts/run_ragas_eval.py rows --label wk11-cache-pass --cache-pass
    .venv/bin/python scripts/run_ragas_eval.py report --label wk11-cache-pass        # judge only, no RAGAS

    # offline (no key, no cost): synthetic rows + token-overlap proxies, banner-marked
    .venv/bin/python scripts/run_ragas_eval.py rows --label offline --offline && ... score/report --label offline

    # W20: the same three steps on the /agent path (graph runtime), tagged eval_results.path
    .venv/bin/python scripts/run_ragas_eval.py rows --label wk20-agent-base-1   --runtime agent --tools base
    .venv/bin/python scripts/run_ragas_eval.py rows --label wk20-better-tools-1 --runtime agent --tools better
    .venv/bin/python scripts/compare_paths.py --base wk20-agent-base-1 wk20-agent-base-2 \
                                             --new wk20-better-tools-1 wk20-better-tools-2

    # W20: re-score only the (row, metric) pairs a judge timeout left empty, then rebuild the report ($0 judge)
    ../.venvs/ragas-eval/bin/python scripts/run_ragas_eval.py score --label wk20-better-tools-1 --missing
    .venv/bin/python scripts/run_ragas_eval.py report --label wk20-better-tools-1 --no-judge

    # DR #2: decline labels for runs stored before the label existed (report labels new runs itself)
    .venv/bin/python scripts/run_ragas_eval.py label-declines --labels wk11-live-1 wk11-live-2

Options: --limit N (dry run on the first N rows, e.g. 5, before paying for 20 x 4 metrics).
Rows live in data/eval_rows/<label>.json (git-ignored: they hold retrieved corpus text); scores and
verdicts are persisted per row in data/answers.db, table eval_results (committed).
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

ROWS_DIR = ROOT / "data" / "eval_rows"
REPORT_DIR = ROOT / "docs" / "eval" / "runs"
THRESHOLDS = ROOT / "eval" / "thresholds.json"
CACHE_PASS_DB = ROOT / "data" / "cache_wk11_pass.db"
METRICS = ("faithfulness", "answer_relevance", "context_precision", "context_recall")


def rows_path(label: str) -> Path:
    return ROWS_DIR / f"{label}.json"


def load_run(label: str) -> dict:
    p = rows_path(label)
    if not p.exists():
        raise SystemExit(f"no rows for {label!r}: run `rows --label {label}` first ({p})")
    return json.loads(p.read_text(encoding="utf-8"))


def save_run(run: dict) -> None:
    ROWS_DIR.mkdir(parents=True, exist_ok=True)
    rows_path(run["label"]).write_text(json.dumps(run, indent=1, ensure_ascii=False), encoding="utf-8")


# ─── 1. rows ─────────────────────────────────────────────────────────────────
def cmd_rows(args) -> int:
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
    from src.eval.golden import load_golden
    from src.eval.harness import GOLDEN_PATH, PARAPHRASES_PATH, build_rows, live_rows
    golden = load_golden(args.questions or GOLDEN_PATH)[: args.limit or None]
    run = {"label": args.label, "created": time.strftime("%Y-%m-%d %H:%M"),
           "kind": args.questions.stem if args.questions else "golden"}
    if args.offline:
        run.update(mode="offline-proxy", rows=build_rows(offline=True, golden=golden))
    else:
        import asyncio
        from src.pipeline.settings import Settings
        from src.rag.qdrant_store import open_index
        settings = Settings()
        index = open_index(str(settings.rag_index))
        run.update(mode="live", settings={"index": str(settings.rag_index), "retrieval": settings.retrieval_mode,
                                          "k": settings.rag_k, "neighbours": list(settings.rag_neighbours),
                                          "model": settings.model, "prompt": str(settings.system_prompt_file)})
        t0 = time.perf_counter()
        if args.runtime == "agent":                       # W20: the same 20 questions through /agent's agent
            from src.agents.agent import build_agent
            from src.eval.harness import AGENT_PATHS, agent_rows, live_kb_version
            ROWS_DIR.mkdir(parents=True, exist_ok=True)
            agent = build_agent(index, settings, runtime="graph", tool_set=args.tools,
                                escalations_db=ROWS_DIR / f"{args.label}.escalations.db")
            run["path"] = AGENT_PATHS[args.tools]
            run["settings"].update(runtime="graph", tools=[t.name for t in agent.tools], planner=agent.planner,
                                   router=agent.router.name, retrieval="dense (search_documents tool)", k=3,
                                   web="offline fixtures" if agent.by_name["search_web"].offline else "Tavily")
            run["rows"] = agent_rows(golden, agent, live_kb_version(index), run["path"])
        elif args.cache_pass:
            from src.rag import cache
            s2 = settings.model_copy(update={"cache_enabled": True, "cache_db": CACHE_PASS_DB})
            cache.clear(CACHE_PASS_DB)
            para = {json.loads(l)["id"]: json.loads(l)["paraphrase"]
                    for l in PARAPHRASES_PATH.read_text().splitlines() if l.strip()}

            async def cache_pass():                       # ONE event loop for both phases (the HTTP clients
                print("priming the cache with the 20 golden questions (not recorded)…", flush=True)  # outlive a loop)
                await live_rows(golden, index, s2, settings.rag_k, use_cache=True, progress=lambda *_: None)
                print("asking the 20 paraphrases with the cache on (threshold "
                      f"{s2.cache_threshold}, guard {'on' if s2.cache_guard else 'off'})…", flush=True)
                return await live_rows(golden, index, s2, settings.rag_k, use_cache=True, questions=para)
            run["rows"] = asyncio.run(cache_pass())
            run["kind"] = "cache-pass"
        else:
            run["rows"] = asyncio.run(live_rows(golden, index, settings, settings.rag_k, use_cache=False))
        run["rows_seconds"] = round(time.perf_counter() - t0, 1)
    run.setdefault("path", "ask")
    for r in run["rows"]:
        r["mode"] = run["mode"]
        r.setdefault("path", run["path"])
    save_run(run)
    cost = sum(r["cost_usd"] for r in run["rows"])
    print(f"{len(run['rows'])} rows ({run['mode']}, {run['kind']}, path {run['path']}) · "
          f"kb_version {run['rows'][0]['kb_version']} · "
          f"answers ${cost:.4f} · {rows_path(args.label)}")
    return 0


# ─── 2. score (eval venv when live) ──────────────────────────────────────────
def missing_by_metric(rows: list[dict]) -> dict[str, list[str]]:
    """{metric: [row ids]} for scores a scored run left empty (judge timeout or parse failure). Rows never
    scored at all are not "missing": run `score` first."""
    out = {m: [r["id"] for r in rows if r.get("scores") and m in r["scores"] and r["scores"][m] is None] for m in METRICS}
    return {m: ids for m, ids in out.items() if ids}


def cmd_score_missing(run: dict) -> int:
    """W20: re-score only the empty (row, metric) pairs, one metric at a time, and merge them into the run."""
    from src.eval.ragas_metrics import score_live
    if run["mode"] != "live":
        raise SystemExit("--missing re-scores live RAGAS runs only")
    todo = missing_by_metric(run["rows"])
    if not todo:
        print("no missing scores: nothing to do")
        return 0
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
    log = []
    for m, ids in todo.items():
        sub = [r for r in run["rows"] if r["id"] in ids]
        print(f"RAGAS {m} on {', '.join(ids)}…", flush=True)
        results, info = score_live(sub, metrics=(m,))
        for r in sub:
            r["scores"][m] = results[m].per_row.get(r["id"])
            print(f"  {r['id']} {m} = {r['scores'][m]}")
        log.append({"metric": m, "ids": ids, "filled": [i for i in ids if results[m].per_row.get(i) is not None],
                    "judge_cost_usd": info.get("judge_cost_usd"), "seconds": info.get("seconds"),
                    "job_timeout_s": info.get("job_timeout_s"), "when": time.strftime("%Y-%m-%d %H:%M")})
    run.setdefault("score_info", {}).setdefault("rescored", []).extend(log)
    save_run(run)
    print(f"  {log}")
    return 0


def cmd_score(args) -> int:
    from src.eval.ragas_metrics import score_live, score_offline
    run = load_run(args.label)
    if args.missing:
        return cmd_score_missing(run)
    rows = run["rows"][: args.limit or None]
    if run["mode"] == "offline-proxy":
        results, info = score_offline(rows), {"ragas_version": None, "judge_model": None, "judge_cost_usd": 0.0}
    else:
        try:
            from dotenv import load_dotenv
            load_dotenv(ROOT / ".env")
        except ImportError:
            pass
        print(f"RAGAS on {len(rows)} rows ({len(args.metrics)} metric(s), one pass)…", flush=True)
        results, info = score_live(rows, metrics=tuple(args.metrics))
    for r in rows:
        r["scores"] = {m: results[m].per_row.get(r["id"]) for m in METRICS if m in results}
        r["ragas_version"] = info.get("ragas_version")
    run["rows"] = rows
    run["score_info"] = info
    save_run(run)
    for m in results:
        print(f"  {results[m]}")
    print(f"  {info}")
    return 0


# ─── 3. report ───────────────────────────────────────────────────────────────
def _metric_results(rows: list[dict], mode: str):
    from src.eval.ragas_metrics import MetricResult, _aggregate
    out = {}
    for m in METRICS:
        per_row = {r["id"]: (r.get("scores") or {}).get(m) for r in rows}
        out[m] = MetricResult(m, mode, _aggregate(per_row), per_row)
    return out


def _judge(rows: list[dict]) -> float:
    import asyncio
    from src.eval.judge import JUDGE_MODEL, judge_one
    from src.eval.kpi import judge_task_success

    async def go():
        cost = 0.0
        for r in rows:
            s = await judge_one(r["question"], r["ground_truth"], r["answer"])
            r.update(accuracy=s.accuracy, groundedness=s.groundedness, judge_model=JUDGE_MODEL,
                     task_success=judge_task_success(s.accuracy, s.groundedness), judge_reason=s.reasoning)
            cost += s.cost_usd
            print(f"  judge {r['id']}  acc {s.accuracy} grd {s.groundedness}  "
                  f"{'success' if r['task_success'] else 'FAIL'}", flush=True)
        return cost
    return asyncio.run(go())


def _label_declines(pairs: list[tuple[str, str, str]]) -> tuple[dict[str, bool], float]:
    """{id: declined} for (id, question, answer) triples, via the W6 refusal classifier (gpt-4o-mini, ~$0.0001 each).
    DR #2: the label lets the gate keep answer quality and safe refusal apart (src/eval/results_store.py)."""
    import asyncio
    from src.eval.rag_metrics import REFUSAL_MODEL, classify_refusal
    from src.pipeline.llm import _client
    from src.pipeline.settings import Settings

    async def go():
        out, cost = {}, 0.0
        client = _client(Settings(model=REFUSAL_MODEL))     # one client, closed before the loop ends
        try:
            for gid, question, answer in pairs:
                out[gid], c = await classify_refusal(question, answer, client)
                cost += c
                if out[gid]:
                    print(f"  declined {gid}: {answer[:100]!r}", flush=True)
        finally:
            await client.close()
        return out, cost
    return asyncio.run(go())


DECLINE_OVERRIDES = ROOT / "eval" / "decline_overrides.json"


def _overrides_for(label: str) -> dict[str, bool]:
    """Hand-adjudicated decline labels for a run (eval/decline_overrides.json): {golden_id: declined}."""
    if not DECLINE_OVERRIDES.exists():
        return {}
    entries = json.loads(DECLINE_OVERRIDES.read_text()).get("overrides", {}).get(label, {})
    return {gid: bool(v["declined"]) for gid, v in entries.items()}


def cmd_label_declines(args) -> int:
    """Backfill decline labels for runs already in data/answers.db (rows whose label is NULL)."""
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
    from src.eval.results_store import read_run, set_declined
    total = 0.0
    for label in args.labels:
        rows = [r for r in read_run(label) if r.get("declined") is None or args.redo]
        fixed = _overrides_for(label)
        if not rows:
            if fixed:
                set_declined(label, fixed)
                print(f"{label}: {len(fixed)} hand override(s) applied")
            else:
                print(f"{label}: nothing to label")
            continue
        labels, cost = _label_declines([(r["golden_id"], r["question"], r["answer"]) for r in rows])
        total += cost
        labels.update(_overrides_for(label))           # hand adjudications always win
        print(f"{label}: {set_declined(label, labels)} rows labelled, {sum(labels.values())} declined · ${cost:.4f}")
    print(f"total ${total:.4f}")
    return 0


def cmd_report(args) -> int:
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
    from src.eval.kpi import compute_kpis, offline_task_success, reportable_count
    from src.eval.results_store import write_rows
    run = load_run(args.label)
    rows, mode = run["rows"], run["mode"]
    scored = any(r.get("scores") for r in rows)
    metrics = _metric_results(rows, mode)
    judge_cost = 0.0
    if mode == "offline-proxy":
        success = offline_task_success(rows, metrics)
        for r in rows:
            r["task_success"] = success[r["id"]]
    else:
        if args.no_judge and all("task_success" in r for r in rows):
            print("reusing the judge verdicts already in the rows file")
            judge_cost = run.get("judge_cost_usd") or 0.0    # keep what the verdicts cost (was reset to $0)
        else:
            judge_cost = _judge(rows)
        todo = [r for r in rows if r.get("declined") is None]
        if todo:
            labels, c = _label_declines([(r["id"], r["question"], r["answer"]) for r in todo])
            for r in todo:
                r["declined"] = labels[r["id"]]
            judge_cost += c
        success = {r["id"]: r["task_success"] for r in rows}
    out = compute_kpis(rows, metrics, success)
    run["kpis"], run["judge_cost_usd"] = out, round(judge_cost, 4)
    save_run(run)
    persist = run["mode"] == "live" or args.persist      # offline proxies stay out of the committed DB
    n_written = write_rows(rows, args.label) if persist else 0
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    report = render_report(run, out, metrics, scored)
    (REPORT_DIR / f"{args.label}.md").write_text(report, encoding="utf-8")
    numeric, na = reportable_count(out["kpis"])
    print(report)
    print(f"\n{n_written} rows -> data/answers.db (eval_results, run_label={args.label}{'' if persist else ': offline, not stored'}) · "
          f"report docs/eval/runs/{args.label}.md · {numeric} numeric + {na} N/A KPIs · judge ${judge_cost:.4f}")
    return 0


def _fmt(v) -> str:
    if v is None:
        return "—"
    if isinstance(v, float):
        return "n/a" if math.isnan(v) else f"{v:.3f}"
    return str(v)


def render_report(run: dict, out: dict, metrics: dict, scored: bool) -> str:
    k, x, a = out["kpis"], out["extras"], out["answerable"]
    info = run.get("score_info", {})
    banner = ("> ⚠️ **MODE: offline-proxy.** Deterministic token-overlap proxies on synthetic rows, for CI. "
              "**Not RAGAS numbers**: never put these in the snapshot.\n\n" if run["mode"] == "offline-proxy" else "")
    lines = [f"# Eval run `{run['label']}` ({run.get('kind', 'golden')})\n\n", banner,
             f"- **eval mode:** `{run['mode']}` · **kb_version:** `{x['kb_version']}` · **rows:** {x['n']} · "
             f"created {run.get('created', '')}\n"]
    if run.get("settings"):
        s = run["settings"]
        lines.append(f"- **app:** {s['index']}, retrieval {s['retrieval']}, k = {s['k']}, {s['model']}, cache bypassed"
                     if run.get("kind") != "cache-pass" else
                     f"- **app:** {s['index']}, retrieval {s['retrieval']}, k = {s['k']}, {s['model']}, cache ON "
                     f"(golden questions cached first, then the paraphrases asked)")
        if any(s.get("neighbours") or []):
            lines.append(f"\n- **neighbours:** {s['neighbours'][0]} chunk(s) before and {s['neighbours'][1]} after each hit")
        if run.get("path", "ask") != "ask":
            lines.append(f"\n- **path:** `{run['path']}` · runtime {s.get('runtime')} · planner {s.get('planner')} · "
                         f"router {s.get('router')} · web {s.get('web')} · tools: {', '.join(s.get('tools', []))}")
        lines.append("\n")
    if info.get("ragas_version"):
        lines.append(f"- **RAGAS:** {info['ragas_version']}, judge `{info['judge_model']}`, embeddings "
                     f"`{info.get('embed_model')}` · judge cost ≈ ${info.get('judge_cost_usd')} · {info.get('seconds')} s\n")
    for rs in info.get("rescored", []):
        lines.append(f"- **re-scored later** (`score --missing`, job timeout {rs.get('job_timeout_s')} s): {rs['metric']} "
                     f"on {', '.join(rs['ids'])} · filled {len(rs['filled'])} of {len(rs['ids'])} · "
                     f"judge cost ≈ ${rs.get('judge_cost_usd')} · {rs.get('seconds')} s · {rs.get('when')}\n")
    if run.get("judge_cost_usd"):
        lines.append(f"- **task-success judge:** W5 judge (rubric v2, gpt-4o) · ≈ ${run['judge_cost_usd']}\n")
    if any(r.get("declined") is not None for r in run["rows"]):
        dec = [r["id"] for r in run["rows"] if r.get("declined")]
        lines.append(f"- **declined (refusal classifier, gpt-4o-mini):** {len(dec)} of {len(run['rows'])}"
                     f"{': ' + ', '.join(dec) if dec else ''} · faithfulness and relevance in the gate use answered rows only\n")
    if scored:
        lines += ["\n## RAG metrics\n\n| Metric | Reads on | All 20 | 18 answerable | judge failures |\n|---|---|---|---|---|\n"]
        from src.eval.ragas_metrics import LAYER
        for m in METRICS:
            if not any(m in (r.get("scores") or {}) for r in run["rows"]):      # M4: score --metrics left it out
                lines.append(f"| {m} | {LAYER[m]} | — (not scored) | — | — |\n")
                continue
            lines.append(f"| {m} | {LAYER[m]} | {_fmt(metrics[m].aggregate)} | {_fmt(a[m])} | {metrics[m].n_failed} |\n")
    lines += ["\n## 8-KPI dashboard\n\n| # | KPI | Value |\n|---|---|---|\n",
              (f"| 1 | Task success rate (offline rule: faithfulness ≥ 0.65 AND relevance ≥ 0.40) | {_fmt(k['1_task_success_rate'])} |\n"
               if run["mode"] == "offline-proxy" else
               f"| 1 | Task success rate (judge: accuracy ≥ 3 AND groundedness ≥ 3) | {_fmt(k['1_task_success_rate'])} |\n"),
              f"| 2 | Grounded response rate (faithfulness) | {_fmt(k['2_grounded_response_rate']) if scored else '— (not scored)'} |\n",
              f"| 3 | Hallucination rate (1 − faithfulness: unsupported-claim density, a proxy) | "
              f"{_fmt(k['3_hallucination_rate']) if scored else '— (not scored)'} |\n",
              f"| 4 | Retrieval hit rate (context precision) | {_fmt(k['4_retrieval_hit_rate']) if scored else '— (not scored)'} |\n",
              (f"| 5 | Tool success rate (execution: tool steps ok / all tool steps) | {_fmt(k['5_tool_success_rate'])} |\n"
               if run.get("path", "ask") != "ask" else f"| 5 | Tool success rate | {k['5_tool_success_rate']} |\n"),
              f"| 6 | Cost per query (USD) | {k['6_cost_per_query_usd']:.6f} |\n",
              f"| 7 | Latency p50 / p95 (ms) | {k['7_latency_p50_ms']:.0f} / {k['7_latency_p95_ms']:.0f} |\n",
              (f"| 8 | Escalation rate (runs that called escalate_to_human) | {_fmt(k['8_escalation_rate'])} |\n"
               if run.get("path", "ask") != "ask" else f"| 8 | Escalation rate | {k['8_escalation_rate']} |\n"),
              "\n## Extensions\n\n",
              f"- cache hit rate {x['cache_hit_rate']} ({x['n_cache_hits']} hits) · cache-hit task success "
              f"{_fmt(x['cache_hit_accuracy'])} · cache-miss task success {_fmt(x['cache_miss_accuracy'])}\n",
              f"- 18 answerable entries: task success {_fmt(a['task_success_rate'])}\n",
              f"- every row tagged `kb_version={x['kb_version']}` (one KB per run, enforced)\n"]
    if run.get("path", "ask") != "ask":
        lines += agent_section(run["rows"])
    if scored:
        faith = metrics["faithfulness"].per_row
        order = sorted(run["rows"], key=lambda r: (faith.get(r["id"]) is not None, faith.get(r["id"]) or 0.0))
        lines += ["\n## Lowest faithfulness first\n\n| id | bucket | faithfulness | relevance | precision | recall | task success |\n"
                  "|---|---|---|---|---|---|---|\n"]
        for r in order[:8]:
            sc = r.get("scores", {})
            lines.append(f"| {r['id']} | {r.get('bucket', '')} | {_fmt(sc.get('faithfulness'))} | "
                         f"{_fmt(sc.get('answer_relevance'))} | {_fmt(sc.get('context_precision'))} | "
                         f"{_fmt(sc.get('context_recall'))} | {'✓' if r.get('task_success') else '✗'} |\n")
    else:
        lines += ["\n## Per row\n\n| id | cache hit | task success | accuracy | groundedness |\n|---|---|---|---|---|\n"]
        for r in run["rows"]:
            lines.append(f"| {r['id']} | {'hit' if r.get('cache_hit') else 'miss'} | "
                         f"{'✓' if r.get('task_success') else '✗'} | {r.get('accuracy', '—')} | {r.get('groundedness', '—')} |\n")
    return "".join(lines)


def agent_section(rows: list[dict]) -> list[str]:
    """W20: what the agent did per question (tools in order, plan, stop reason, escalation). No corpus text."""
    from collections import Counter
    use = Counter(st["tool"] for r in rows for st in r.get("tool_steps", []))
    calls = [len(r.get("tool_steps", [])) for r in rows]
    out = ["\n## Agent path\n\n",
           f"- tool calls: {sum(calls)} over {len(rows)} questions ({sum(calls) / len(rows):.2f} per question) · "
           + " · ".join(f"{t} {n}" for t, n in use.most_common()) + "\n",
           f"- escalated: {', '.join(r['id'] for r in rows if r.get('escalated')) or 'none'} · planned: "
           f"{', '.join(r['id'] for r in rows if r.get('planned')) or 'none'} · stopped early: "
           f"{', '.join(r['id'] + ' (' + str(r.get('stop_reason')) + ')' for r in rows if r.get('stop_reason') != 'final') or 'none'}\n",
           "\n| id | tools (in order) | passages read | task success |\n|---|---|---|---|\n"]
    for r in rows:
        tools = " → ".join(st["tool"] + ("" if st["status"] == "ok" else f" ({st['status']})")
                           for st in r.get("tool_steps", [])) or "(none)"
        out.append(f"| {r['id']} | {tools}{' · **escalated**' if r.get('escalated') else ''} | "
                   f"{len(r.get('retrieved', []))} | {'✓' if r.get('task_success') else '✗'} |\n")
    return out


# ─── 4. compare -> thresholds ───────────────────────────────────────────────
def cmd_compare(args) -> int:
    runs = [load_run(lbl) for lbl in args.labels]
    names = list(METRICS) + ["task_success_rate"]

    def aggs(run):
        a = run["kpis"]["answerable"] if args.answerable else None
        out = {}
        for m in METRICS:
            vals = [r["scores"][m] for r in run["rows"] if r.get("scores", {}).get(m) is not None
                    and (not args.answerable or r.get("bucket") != "edge")]
            out[m] = sum(vals) / len(vals) if vals else float("nan")
        out["task_success_rate"] = a["task_success_rate"] if a else run["kpis"]["kpis"]["1_task_success_rate"]
        return out

    table = {lbl: aggs(r) for lbl, r in zip(args.labels, runs)}
    proposal = {}
    print(f"{'metric':<20}" + "".join(f"{lbl:>16}" for lbl in args.labels) + f"{'spread':>10}{'bar':>8}")
    for m in names:
        vals = [table[lbl][m] for lbl in args.labels]
        spread = max(vals) - min(vals)
        margin = max(args.min_margin, spread)                # noise seen, or the floor margin
        bar = math.floor((min(vals) - margin) * 100) / 100   # rounded DOWN to 0.01
        proposal[m] = {"bar": bar, "baseline_min": round(min(vals), 4), "spread": round(spread, 4)}
        print(f"{m:<20}" + "".join(f"{v:>16.3f}" for v in vals) + f"{spread:>10.3f}{bar:>8.2f}")
    if args.write:
        doc = {"_rule": (f"bar = lowest baseline run - max(run-to-run spread, {args.min_margin}), rounded down to 0.01; "
                         "set from live runs, never from offline proxies (ADR 0001 §17)"),
               "_baseline_runs": args.labels, "_population": "18 answerable" if args.answerable else "all 20",
               "_kb_version": runs[0]["rows"][0]["kb_version"], "_set": time.strftime("%Y-%m-%d"),
               "_judge": {"ragas_version": runs[0].get("score_info", {}).get("ragas_version"),
                          "ragas_judge": runs[0].get("score_info", {}).get("judge_model"),
                          "answer_relevancy_strictness": runs[0].get("score_info", {}).get("answer_relevancy_strictness"),
                          "task_success_judge": "gpt-4o, rubric v2 (src/eval/judge.py)"},
               "thresholds": proposal}
        if THRESHOLDS.exists():                         # keep the DR #2 refusal bars: they aren't derived from runs
            old = json.loads(THRESHOLDS.read_text())
            if "_refusals" in old:
                doc["_refusals"] = old["_refusals"]
        THRESHOLDS.parent.mkdir(parents=True, exist_ok=True)
        THRESHOLDS.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")
        print(f"wrote {THRESHOLDS}")
    return 0


def parse_args(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("rows")
    r.add_argument("--label", required=True)
    r.add_argument("--offline", action="store_true")
    r.add_argument("--cache-pass", action="store_true")
    r.add_argument("--limit", type=int)
    r.add_argument("--questions", type=Path, help="another question set in the golden-set format, for example "
                   "data/holdout_set.jsonl (default: data/golden_set.jsonl)")
    r.add_argument("--runtime", choices=("ask", "agent"), default="ask",
                   help="W20: ask = rag_answer (/ask, the default); agent = the graph agent (/agent)")
    r.add_argument("--tools", choices=("base", "better"), default="base",
                   help="W20, with --runtime agent: base = the five W13/W17 tools; better = + the two W20 tools")
    s = sub.add_parser("score")
    s.add_argument("--label", required=True)
    s.add_argument("--limit", type=int)
    s.add_argument("--metrics", nargs="+", choices=METRICS, default=list(METRICS),
                   help="M4: score only these (default: all four)")
    s.add_argument("--missing", action="store_true",
                   help="W20: re-score only the (row, metric) pairs left empty by a judge failure")
    rp = sub.add_parser("report")
    rp.add_argument("--label", required=True)
    rp.add_argument("--no-judge", action="store_true", help="reuse verdicts already in the rows file")
    rp.add_argument("--persist", action="store_true", help="also store an offline run in data/answers.db")
    ld = sub.add_parser("label-declines", help="backfill decline labels for stored runs (DR #2)")
    ld.add_argument("--labels", nargs="+", required=True)
    ld.add_argument("--redo", action="store_true", help="relabel rows that already have a label")
    c = sub.add_parser("compare")
    c.add_argument("--labels", nargs="+", required=True)
    c.add_argument("--answerable", action="store_true", help="the 18 answerable entries only")
    c.add_argument("--min-margin", type=float, default=0.03)
    c.add_argument("--write", action="store_true")
    return p.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)
    return {"rows": cmd_rows, "score": cmd_score, "report": cmd_report, "compare": cmd_compare,
            "label-declines": cmd_label_declines}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
