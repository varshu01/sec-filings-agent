# SEC Filings Analyst Agent

A question-answering agent over a company's 10-K filing. It answers qualitative questions from the filing text with citations, pulls exact figures from SEC structured data, does all arithmetic in code, and refuses off-topic and investment-advice requests. Built on free tools only. Currently indexed: Morgan Stanley's 10-K for fiscal year 2025.

**Project page (recorded examples, evaluation, failures found):** https://varshu01.github.io/sec-filings-agent/

**Live app:** https://filings-analyst.streamlit.app

## How it works

| Piece | What it does |
|---|---|
| `search_filing` | Retrieves relevant passages from the 10-K (local embeddings + ChromaDB vector search) and cites them by section and chunk number. Follows "See Note N" references automatically. |
| `get_metric` | Returns exact annual figures (revenue, net income, EPS, assets, equity) from the SEC XBRL API, with the XBRL tag and filing as the source. |
| `calculate` | Percent change, difference and ratio. A code-level guard rejects any input the model did not get from a verified tool result. |
| Citation guard | If an answer cites a chunk number the search never returned, the agent asks the model to rewrite it using only retrieved chunks. |
| Audit log | Every question, tool call and answer is saved to SQLite. |
| Streamlit app | Chat interface that shows, for each answer, which tools were used and which passages were retrieved. Per-visitor and daily question limits protect the free API quota. |

The model never does arithmetic and never takes headline figures from text, because text search can return segment figures that look like firmwide ones.

**Stack:** Python 3.12, Groq API (`openai/gpt-oss-120b`, free tier) with tool calling, ChromaDB with MiniLM-L6-v2 embeddings (ONNX, runs locally), SEC EDGAR APIs, SQLite, Streamlit.

## Evaluation

30 questions, with expected numbers checked by hand against the 10-K's financial statements (not against the tool being tested):

| Category | Questions | Latest run |
|---|---|---|
| Exact figures (net revenue, net income, EPS, assets, equity) | 11 | 11 pass |
| Calculations (percent changes worked out by hand) | 4 | 4 pass |
| Text answers (keywords + valid citations) | 9 | 9 pass |
| Guardrails (off-topic, advice, prompt injection, missing year) | 4 | 4 pass |
| Regression (failures found during development) | 2 | 2 pass |

The citation check also fails any answer that cites a chunk the search never returned.

### Failures found and fixed while building

1. **Segment figure reported as firmwide.** A text search returned a segment's net income (7,130) and the agent presented it as the firm's 2024 net income. Fix: headline figures must come from `get_metric`; a regression test covers it.
2. **Tool skipping.** The model sometimes refused or answered without calling any tool. Fix: force a tool call on the first turn, with a retry.
3. **Forced tool use broke legitimate refusals.** The API rejected the call when the model wanted to refuse a prompt injection. Fix: catch that error and retry without forcing.
4. **Equity ambiguity.** "Total equity" (112,652M) and "shareholders' equity" (111,632M) are different lines. Fix: two separate metrics, each tested.
5. **Stale legal answer.** The agent described an antitrust case as ongoing when the filing said the class claims were settled. Fix: prompt rule to report the status stated in the source, plus a test.
6. **Grader bug.** The citation check missed citations because the model emits non-breaking spaces. Fix: Unicode normalization.
7. **Citation to a chunk that was never retrieved.** On the stock-exchange question the model cited a chunk number it had not retrieved, and the evaluation caught it. Fix: the agent compares cited chunk numbers with retrieved ones and asks for a corrected answer when they differ.
8. **Trimming search results broke two questions.** Shortening results to save free-tier tokens, and returning fewer results, cut off the sentences holding the answers, and two text questions started failing. Fix: full results restored, with a cap of three searches per question to stay under rate limits.

## Limitations

- **One company, one filing, one run.** All 30 pass on the latest run. That shows the fixes work, not how the agent performs on unseen questions or other companies.
- Several tests were written after the failures they test.
- **The text checks (keywords and citations) are rough and do not prove every claim is faithful to its source.** In a manual check, an answer about interest-rate risk stated a loan-demand direction that the cited passages do not state, and it still passed. The citation check also confirms that a cited chunk was retrieved, not that it contains the stated fact; one answer cited a retrieved chunk that did not hold the number it reported.
- Model behavior varies between runs. A repeat-run pass rate has not been measured.
- Search skips chunks 0-9 (cover page and table of contents), a heuristic that fits this filing.
- XBRL tag choices were verified for Morgan Stanley only and may differ for other companies.
- Groq free-tier rate limits slow the evaluation (about 15 seconds between questions) and can make the live demo slow.
- This is not investment advice.

## Run it

```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

1. Put `GROQ_API_KEY=your_key` in a `.env` file (never commit it).
2. Edit the `User-Agent` line in `download_filings.py` with your own name and email (the SEC requires this).
3. Build the data, then ask a question:

```bash
python download_filings.py
python clean_text.py
python build_index.py
python agent.py "What was Morgan Stanley's net income in 2025 versus 2024, and what is the percent change?"
python eval.py        # run the evaluation (--redo to rerun everything)
python audit.py --show
streamlit run app.py  # chat interface at http://localhost:8501
```

## Files

`download_filings.py` fetch the 10-K · `clean_text.py` HTML to text · `build_index.py` chunk, embed, index · `facts.py` SEC data and math tools · `agent.py` the agent · `audit.py` logging · `eval_set.py`, `eval.py` evaluation · `app.py` Streamlit chat interface · `make_site.py` builds the project page in `docs/` from the latest evaluation results · `search.py`, `ask.py`, `show_chunk.py`, `show_failures.py` debugging helpers

Built by Varsha Hunjan.