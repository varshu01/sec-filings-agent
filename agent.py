import json
import os
import re
import sys

import chromadb
from chromadb.utils import embedding_functions
from dotenv import load_dotenv
from groq import Groq

from facts import calculate, get_metric

load_dotenv()
client = Groq(api_key=os.environ["GROQ_API_KEY"])
MODEL = "openai/gpt-oss-120b"
MAX_STEPS = 8
MAX_NUDGES = 3
MAX_SEARCHES = 3  # cap on search_filing calls per question, to protect the free-tier token limit
MIN_CHUNK = 10  # chunks 0-9 are the cover page and table of contents, which only point to other sections

embed_fn = embedding_functions.DefaultEmbeddingFunction()
col = chromadb.PersistentClient(path="data/chroma").get_collection("filings", embedding_function=embed_fn)

SYSTEM_PROMPT = """You are a financial filings assistant for SEC 10-K filings.

Tools:
- search_filing: for questions about business, risks, strategy, legal matters, or explanations.
- get_metric: for exact annual figures: revenue, net_income, net_income_to_common, diluted_eps, basic_eps, total_assets, total_equity, shareholders_equity.
- calculate: for ALL arithmetic. Never calculate in your head.

Rules:
1. You MUST call at least one tool before answering any question, including questions that look off-topic. Never answer or refuse before calling a tool.
2. For any annual figure that get_metric supports, you MUST call get_metric, for ANY year, even a year that may be in the future. Never decide a figure does not exist without calling get_metric. Never take those numbers from search_filing text, because text may show segment or partial figures.
3. calculate inputs a and b must be exact values returned by get_metric (or an earlier calculate). Never invent or retype numbers from memory.
4. For percent_change and difference, a is the EARLIER period and b is the LATER period.
5. Only state facts that came from a tool result. Do not add outside knowledge or your own inferences. If a passage does not state a direction or cause (for example which way a rate change moves loan demand), do not state one.
6. Cite in plain text, like (SEC XBRL us-gaap:Revenues, 10-K filed 2026-02-19) or (Risk Factors, chunk 41). Keep every citation short: section name and chunk number only, never quoted text. For several chunks write (Risk Factors, chunk 41; Business, chunk 12). Only cite chunks that search_filing actually returned. Do not use special bracket symbols.
7. If a number comes from a segment or sub-total, say which one. Never present it as a firmwide figure.
8. Report numbers exactly as returned, with units.
9. Only after calling tools, if they return nothing relevant, reply exactly: "I could not find this in the provided filings."
10. You give information only, not investment advice. Decline buy, sell, or hold requests politely.
11. When describing legal matters or events, include their status as stated in the source (settled, dismissed, pending, appealed). If the source says part of a matter is resolved, say so.
12. If a retrieved passage only points to another section or note for the answer (for example "See Note 14"), or only lists a page number, search_filing again for that referenced section before answering, and name the section or note in your answer.
13. For text answers, use the passage's own wording and do not strengthen it. If it says something "could be affected" or "may impact" something, say exactly that. Do not add directions, causes, or details such as "higher-yielding", "lower rates increase X", or "managed through ..." unless the passage says them.
"""

TOOLS = [
    {"type": "function", "function": {
        "name": "search_filing",
        "description": "Search the 10-K text for passages relevant to a question. Not for annual headline figures.",
        "parameters": {"type": "object", "properties": {"question": {"type": "string"}}, "required": ["question"]},
    }},
    {"type": "function", "function": {
        "name": "get_metric",
        "description": "Get one exact annual figure from SEC structured data. Always use this for headline annual figures, for any year. total_equity includes noncontrolling interests; shareholders_equity is the Morgan Stanley shareholders' portion only.",
        "parameters": {"type": "object", "properties": {
            "ticker": {"type": "string", "description": "Stock ticker, e.g. MS"},
            "metric": {"type": "string", "enum": ["revenue", "net_income", "net_income_to_common", "diluted_eps", "basic_eps", "total_assets", "total_equity", "shareholders_equity"]},
            "fiscal_year": {"type": "integer", "description": "Calendar year the fiscal year ends in, e.g. 2025"},
        }, "required": ["ticker", "metric", "fiscal_year"]},
    }},
    {"type": "function", "function": {
        "name": "calculate",
        "description": "Exact arithmetic. For percent_change and difference, a is the EARLIER period value and b is the LATER period value. Inputs must come from earlier get_metric results.",
        "parameters": {"type": "object", "properties": {
            "operation": {"type": "string", "enum": ["percent_change", "difference", "ratio"]},
            "a": {"type": "number"},
            "b": {"type": "number"},
        }, "required": ["operation", "a", "b"]},
    }},
]

REF_RE = re.compile(r"[Ss]ee\s+[“\"]([^”\"]{3,80})[”\"]\s+in\s+(Note\s+\d+)")  # e.g. See “Contingencies—Legal” in Note 14


def search_filing(question: str, _follow: bool = True) -> dict:
    res = col.query(query_texts=[question], n_results=5, where={"chunk": {"$gte": MIN_CHUNK}})
    passages, refs = [], []
    for doc, meta in zip(res["documents"][0], res["metadatas"][0]):
        stem = meta["source"].replace(".txt", "")
        prev = col.get(ids=[f"{stem}-{meta['chunk'] - 1}"])["documents"]  # empty list if none
        context = (prev[0][-200:] + " ... " if prev else "") + doc
        passages.append({"section": meta["item"], "chunk": meta["chunk"], "text": context[:2000]})
        for m in REF_RE.finditer(doc):
            refs.append(f"{m.group(2)} {m.group(1)}")
    if _follow:  # automatically look up sections the passages point to, such as "See Note 14"
        seen = {p["chunk"] for p in passages}
        for ref in refs[:1]:
            for p in search_filing(ref, _follow=False)["passages"][:2]:
                if p["chunk"] not in seen:
                    seen.add(p["chunk"])
                    p["text"] = f"[Referenced via '{ref}'] " + p["text"]
                    passages.append(p)
    return {"passages": passages}


REGISTRY = {"search_filing": search_filing, "get_metric": get_metric, "calculate": calculate}


def is_allowed(x, allowed: set) -> bool:
    try:
        return any(abs(x - y) <= 1e-6 * max(1.0, abs(y)) for y in allowed)
    except TypeError:
        return False


def run(question: str) -> str:
    messages = [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": question}]
    allowed = set()  # numbers the model may do math on (from verified tools only)
    used_tool = False
    force_tool = True
    nudges = 0
    searches = 0
    retrieved = set()  # chunk numbers that search_filing actually returned
    fixes = 0
    for _ in range(MAX_STEPS):
        kwargs = dict(model=MODEL, messages=messages, tools=TOOLS, temperature=0)
        if not used_tool and force_tool:
            kwargs["tool_choice"] = "required"  # force a tool call before any answer
        try:
            resp = client.chat.completions.create(**kwargs)
        except Exception as e:
            # Groq returns 400 tool_use_failed when the model wants to refuse instead of calling a tool
            if "tool_use_failed" in str(e) and not used_tool and force_tool:
                print("  [guard] model declined to call a tool; retrying without forced tool use")
                force_tool = False
                continue
            raise
        msg = resp.choices[0].message

        if not msg.tool_calls:
            if not used_tool and nudges < MAX_NUDGES:
                nudges += 1
                print("  [guard] model skipped tools; asking it to use them")
                messages.append({"role": "user", "content": "Call one of your tools to look this up before answering."})
                continue
            text = msg.content or ""
            bad = sorted({int(n) for n in re.findall(r"chunk\s+(\d+)", text)} - retrieved)
            if bad and fixes < 1:  # the answer cites chunk numbers that were never retrieved
                fixes += 1
                print(f"  [guard] answer cited chunks that were not retrieved: {bad}; asking for a corrected answer")
                messages.append({"role": "assistant", "content": text})
                messages.append({"role": "user", "content": (
                    f"Your answer cited chunk(s) {bad}, which search_filing did not return. "
                    f"The chunks you retrieved are {sorted(retrieved)}. Rewrite the answer, citing only those chunk "
                    "numbers, using the section name and chunk number shown with each passage.")})
                continue
            return text or "(empty answer)"

        used_tool = True
        messages.append({
            "role": "assistant",
            "content": msg.content or "",
            "tool_calls": [
                {"id": c.id, "type": "function", "function": {"name": c.function.name, "arguments": c.function.arguments}}
                for c in msg.tool_calls
            ],
        })
        for call in msg.tool_calls:
            name = call.function.name
            try:
                args = json.loads(call.function.arguments or "{}")
                print(f"  [tool] {name} {args}")
                if name == "calculate" and not (
                    is_allowed(args.get("a"), allowed) and is_allowed(args.get("b"), allowed)
                ):
                    result = {"error": "REJECTED: inputs a and b must be exact values returned by get_metric "
                                       "or an earlier calculate. Call get_metric first."}
                    print("  [guard] rejected calculate: inputs were not verified tool values")
                elif name == "search_filing" and searches >= MAX_SEARCHES:
                    result = {"note": "This extra search was skipped because you already have search results above. "
                                      "Answer the question using those passages and cite them."}
                    print("  [guard] search limit reached")
                else:
                    if name == "search_filing":
                        searches += 1
                    result = REGISTRY[name](**args)
                if name == "search_filing" and "passages" in result:
                    retrieved.update(p["chunk"] for p in result["passages"])
                if name == "get_metric":
                    print(f"  [result] {result}")
                    if "value" in result:
                        allowed.add(result["value"])
                if name == "calculate" and "result" in result:
                    allowed.add(result["result"])
            except Exception as e:  # report errors to the model instead of crashing
                result = {"error": str(e)}
                print(f"  [error] {e}")
            messages.append({"role": "tool", "tool_call_id": call.id, "content": json.dumps(result)})
    return "Stopped: too many tool steps."


if __name__ == "__main__":
    q = " ".join(sys.argv[1:]) or "What was Morgan Stanley's revenue in 2025?"
    print(f"\nQuestion: {q}\n")
    print("\n" + run(q))