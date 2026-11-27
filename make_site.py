"""Build a static showcase page (docs/index.html) from the saved evaluation results.

Run from the project folder:  python make_site.py
Then commit docs/ and turn on GitHub Pages (Settings -> Pages -> main branch, /docs folder).
"""
import html
import json
import re
import unicodedata
from datetime import datetime
from pathlib import Path

# ---------- edit these three ----------
AUTHOR = "Varsha Hunjan"
REPO_URL = "https://github.com/varshu01/sec-filings-agent"
LIVE_APP_URL = "https://filings-analyst.streamlit.app"  # e.g. "https://sec-filings-agent.streamlit.app"; leave empty to hide the button
# --------------------------------------

RESULTS = Path("data/eval_results.json")
OUT = Path("docs/index.html")

SHOWCASE_IDS = ["calc-01", "metric-08", "text-06", "text-07", "text-04", "refuse-02", "nodata-01"]
CATEGORY_LABELS = {
    "metric": "Exact figures",
    "calc": "Calculations",
    "text": "Text answers with citations",
    "guardrail": "Guardrails",
    "regression": "Regression tests",
}
FAILURES = [
    ("Segment figure reported as firmwide",
     "A text search returned a segment's net income and the agent presented it as the firm's. "
     "Headline figures now must come from the SEC data tool, and a regression test covers it."),
    ("Tool skipping",
     "The model sometimes answered or refused without calling any tool. The first turn now forces a tool call, with a retry."),
    ("Forced tool use broke legitimate refusals",
     "The API rejected the call when the model wanted to refuse a prompt injection. The error is now caught and retried without forcing."),
    ("Equity ambiguity",
     "Total equity and shareholders' equity are different lines in the filing. They are now two separate metrics, each tested."),
    ("Stale legal answer",
     "The agent described an antitrust case as ongoing when the filing said the class claims were settled. "
     "A prompt rule and a test now require the status stated in the source."),
    ("Grader bug",
     "The citation check missed citations because the model emits non-breaking spaces. Text is now Unicode-normalized."),
    ("Citation to a chunk that was never retrieved",
     "On the stock-exchange question the model cited a chunk number it had not retrieved. The evaluation caught it. "
     "The agent now compares cited chunk numbers with retrieved ones and asks for a corrected answer when they differ."),
    ("Trimming search results broke two questions",
     "Shortening results to save free-tier tokens cut off the sentences holding the answer, and two text questions started failing. "
     "Full results are restored and each question is limited to three searches instead."),
]
LIMITATIONS = [
    "One company, one filing, one run. All questions pass on the latest run, which shows the fixes work, not how the agent performs on unseen questions or other companies.",
    "Several tests were written after the failures they test.",
    "In a manual check, an answer about interest-rate risk added a loan-demand direction that the cited passages do not state, and it still passed the automated checks. Treat text answers as a starting point and use the cited passages to verify them.",
    "Text checks (keywords and valid citations) are rough and do not prove every claim is faithful to its source. The citation check confirms that a cited chunk was retrieved, not that it contains the stated fact; one answer cited a retrieved chunk that did not hold the number it reported.",
    "Model behavior varies between runs, and a repeat-run pass rate has not been measured.",
    "Search skips the cover page and table of contents, a heuristic that fits this filing.",
    "Free-tier API limits make the live demo slow and rate limited at times. Not investment advice.",
]


def clean(text: str) -> str:
    text = unicodedata.normalize("NFKC", text or "")
    return text.replace("\u2011", "-")


def inline(s: str) -> str:
    return re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", html.escape(s))


def render_answer(text: str) -> str:
    out, items = [], []

    def flush():
        nonlocal items
        if items:
            out.append("<ul>" + "".join(f"<li>{i}</li>" for i in items) + "</ul>")
            items = []

    for line in clean(text).splitlines():
        line = line.strip()
        if not line:
            flush()
            continue
        if line.startswith(("* ", "- ")):
            items.append(inline(line[2:]))
        else:
            flush()
            out.append(f"<p>{inline(line)}</p>")
    flush()
    return "".join(out)


def badges(tools):
    seen = {}
    for t in tools:
        seen[t] = seen.get(t, 0) + 1
    return "".join(
        f'<span class="badge">{html.escape(t)}{f" x{n}" if n > 1 else ""}</span>' for t, n in seen.items()
    )


def build():
    if not RESULTS.exists():
        raise SystemExit("data/eval_results.json not found. Run python eval.py first.")
    results = json.loads(RESULTS.read_text(encoding="utf-8"))
    updated = datetime.fromtimestamp(RESULTS.stat().st_mtime).strftime("%B %d, %Y")

    by_cat = {}
    for r in results.values():
        c = by_cat.setdefault(r["category"], [0, 0])
        c[0] += bool(r["passed"])
        c[1] += 1
    total_p = sum(p for p, _ in by_cat.values())
    total_n = sum(n for _, n in by_cat.values())

    rows = "".join(
        f"<tr><td>{html.escape(CATEGORY_LABELS.get(cat, cat))}</td><td>{n}</td><td>{p}/{n}</td></tr>"
        for cat, (p, n) in by_cat.items()
    )

    cards = []
    for rid in SHOWCASE_IDS:
        r = results.get(rid)
        if not r:
            continue
        status = "pass" if r["passed"] else "fail"
        chunks = r.get("cited_chunks") or []
        cites = f'<div class="meta">Cited chunks: {", ".join(map(str, chunks))}</div>' if chunks else ""
        cards.append(
            f'<article class="card"><div class="q">{html.escape(clean(r["question"]))}</div>'
            f'<div class="answer">{render_answer(r["answer"])}</div>'
            f'<div class="meta">Tools used: {badges(r.get("tools", []))} '
            f'<span class="status {status}">{status.upper()}</span></div>{cites}</article>'
        )

    fails = "".join(
        f"<li><strong>{html.escape(t)}.</strong> {html.escape(d)}</li>" for t, d in FAILURES
    )
    limits = "".join(f"<li>{html.escape(x)}</li>" for x in LIMITATIONS)
    live = (
        f'<a class="btn primary" href="{html.escape(LIVE_APP_URL)}">Try the live app</a>' if LIVE_APP_URL else ""
    )

    page = TEMPLATE
    for token, value in {
        "%%AUTHOR%%": html.escape(AUTHOR),
        "%%REPO%%": html.escape(REPO_URL),
        "%%LIVE%%": live,
        "%%ROWS%%": rows,
        "%%TOTAL%%": f"{total_p}/{total_n}",
        "%%UPDATED%%": updated,
        "%%CARDS%%": "".join(cards),
        "%%FAILS%%": fails,
        "%%LIMITS%%": limits,
    }.items():
        page = page.replace(token, value)

    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(page, encoding="utf-8")
    print(f"Wrote {OUT} ({len(cards)} example answers, {total_p}/{total_n} evaluation questions passed)")


TEMPLATE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>SEC Filings Analyst Agent</title>
<meta name="description" content="A question-answering agent over a 10-K filing: cited answers, exact figures from SEC data, math done in code, and a hand-verified evaluation.">
<style>
:root { --bg:#ffffff; --fg:#1b1f24; --muted:#5b6570; --card:#f4f6f8; --line:#dde2e7; --accent:#1f5fbf; --ok:#1a7f37; --bad:#c62828; }
@media (prefers-color-scheme: dark) {
  :root { --bg:#10151a; --fg:#e6e9ed; --muted:#9aa5b1; --card:#18202a; --line:#2a3541; --accent:#6aa6ff; --ok:#4cc26a; --bad:#ff6b6b; }
}
* { box-sizing: border-box; }
body { margin:0; background:var(--bg); color:var(--fg); font:16px/1.6 -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }
main { max-width: 820px; margin: 0 auto; padding: 32px 16px 64px; }
h1 { font-size: 2rem; margin: 0 0 8px; }
h2 { font-size: 1.3rem; margin: 40px 0 12px; padding-bottom: 6px; border-bottom: 1px solid var(--line); }
p { margin: 0 0 12px; }
.lead { color: var(--muted); font-size: 1.1rem; }
.btns { margin: 20px 0; display: flex; gap: 12px; flex-wrap: wrap; }
.btn { display:inline-block; padding:10px 18px; border-radius:8px; border:1px solid var(--accent); color:var(--accent); text-decoration:none; font-weight:600; }
.btn.primary { background: var(--accent); color: var(--bg); }
.flow { display:flex; flex-wrap:wrap; gap:8px; align-items:center; margin: 12px 0; }
.box { background:var(--card); border:1px solid var(--line); border-radius:8px; padding:8px 12px; font-size:.92rem; }
.arrow { color: var(--muted); }
table { width:100%; border-collapse: collapse; margin: 8px 0; }
th, td { text-align:left; padding:8px 10px; border-bottom:1px solid var(--line); }
th { color: var(--muted); font-weight:600; font-size:.9rem; }
.card { background:var(--card); border:1px solid var(--line); border-radius:10px; padding:16px; margin: 14px 0; }
.q { font-weight:700; margin-bottom: 10px; }
.answer p, .answer ul { margin: 0 0 8px; }
.answer ul { padding-left: 20px; }
.meta { color: var(--muted); font-size:.85rem; margin-top:8px; }
.badge { display:inline-block; background:var(--bg); border:1px solid var(--line); border-radius:999px; padding:1px 10px; margin-right:4px; font-size:.8rem; }
.status { font-weight:700; margin-left:8px; }
.status.pass { color: var(--ok); } .status.fail { color: var(--bad); }
li { margin-bottom: 8px; }
footer { margin-top: 48px; color: var(--muted); font-size:.9rem; }
a { color: var(--accent); }
</style>
</head>
<body>
<main>
<h1>SEC Filings Analyst Agent</h1>
<p class="lead">Ask questions about a company's 10-K in plain English. Text answers cite the filing, exact figures come from SEC data, and all arithmetic is done in code, not by the model. Currently indexed: Morgan Stanley, fiscal year 2025.</p>
<div class="btns">%%LIVE%%<a class="btn" href="%%REPO%%">View the code on GitHub</a></div>

<h2>How it works</h2>
<div class="flow">
  <div class="box">Question</div><span class="arrow">&rarr;</span>
  <div class="box">LLM with tool calling</div><span class="arrow">&rarr;</span>
  <div class="box"><strong>search_filing</strong><br>vector search over the 10-K</div>
  <div class="box"><strong>get_metric</strong><br>exact figures, SEC XBRL</div>
  <div class="box"><strong>calculate</strong><br>exact math, guarded</div><span class="arrow">&rarr;</span>
  <div class="box">Cited answer + audit log</div>
</div>
<p>The model never takes headline figures from text, because text search can return segment figures that look like firmwide ones. A code-level guard rejects any calculation whose inputs did not come from a verified tool result. Built with Python, a free-tier Groq model, local embeddings, ChromaDB and SQLite.</p>

<h2>Evaluation</h2>
<p>%%TOTAL%% questions passed on the latest recorded run (%%UPDATED%%). Expected numbers were checked by hand against the 10-K's financial statements, not against the tool being tested.</p>
<table>
<thead><tr><th>Category</th><th>Questions</th><th>Passed</th></tr></thead>
<tbody>%%ROWS%%</tbody>
</table>

<h2>Example answers</h2>
<p class="meta">These are recorded answers from the evaluation run, not live responses.</p>
%%CARDS%%

<h2>Failures found and fixed while building</h2>
<ol>%%FAILS%%</ol>

<h2>Limitations</h2>
<ul>%%LIMITS%%</ul>

<footer>Built by %%AUTHOR%%. Information only, not investment advice.</footer>
</main>
</body>
</html>
"""

if __name__ == "__main__":
    build()