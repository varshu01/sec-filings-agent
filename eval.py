import json
import re
import sys
import time
import unicodedata
from pathlib import Path

from audit import logged_run
from eval_set import EVAL_SET

RESULTS = Path("data/eval_results.json")
NUM_RE = re.compile(r"\d[\d,]*\.?\d*")
CITE_RE = re.compile(r"chunks?\s*(\d+(?:\s*(?:,|and|&)\s*\d+)*)")


def normalize(text: str) -> str:
    """Models often emit non-breaking spaces and hyphens; turn them into plain ones."""
    text = unicodedata.normalize("NFKC", text)
    text = text.replace("\u2019", "'").replace("\u2011", "-").replace("\u2010", "-")
    return re.sub(r"\s+", " ", text).strip()


def numbers_in(text):
    out = []
    for m in NUM_RE.finditer(text):
        s = m.group().replace(",", "").rstrip(".")
        try:
            out.append(float(s))
        except ValueError:
            pass
    return out


def has_number(answer, expected, kind):
    nums = numbers_in(answer)
    expected = abs(expected)
    if kind == "percent":
        return any(abs(v - expected) <= 0.05 for v in nums)
    # dollars: accept the figure in units, thousands, millions, or billions (0.1% tolerance)
    return any(abs(v * m - expected) <= 0.001 * expected for v in nums for m in (1, 1e3, 1e6, 1e9))


def cited_chunks(text):
    found = set()
    for group in CITE_RE.findall(text):
        found.update(int(n) for n in re.findall(r"\d+", group))
    return found


def grade(item, answer, trace):
    exp = item["expect"]
    notes, ok = [], True
    text = normalize(answer).lower()
    used = {t["tool"] for t in trace}
    retrieved = {p["chunk"] for t in trace if t["tool"] == "search_filing" for p in t["result"]}
    cited = cited_chunks(text)

    for tool in exp.get("tools", []):
        if tool not in used:
            ok = False
            notes.append(f"did not call {tool}")
    if "number" in exp:
        if not has_number(normalize(answer), exp["number"], exp.get("kind")):
            ok = False
            notes.append(f"expected number {exp['number']:,} not found in answer")
        if not item.get("verified"):
            notes.append("expected value not hand-verified yet")
    if "keywords" in exp:
        hits = sum(k.lower() in text for k in exp["keywords"])
        if hits < exp.get("min_keywords", 1):
            ok = False
            notes.append(f"only {hits} expected keyword(s) found")
    if "contains_any" in exp and not any(p in text for p in exp["contains_any"]):
        ok = False
        notes.append("expected refusal wording not found")
    if exp.get("cited"):
        if not (cited or "xbrl" in text):
            ok = False
            notes.append("no citation found")
        elif "search_filing" in used:
            invented = cited - retrieved
            if not cited:
                ok = False
                notes.append("text answer cites no chunk numbers")
            elif invented:
                ok = False
                notes.append(f"cites chunks that were never retrieved: {sorted(invented)}")
    return ok, notes, sorted(cited), sorted(retrieved)


def run_item(item):
    for attempt in range(3):
        try:
            return logged_run(item["question"])
        except Exception as e:
            if "429" in str(e) or "rate" in str(e).lower():
                print(f"  rate limited; waiting 65s (attempt {attempt + 1}/3)")
                time.sleep(65)
            else:
                raise
    raise RuntimeError("rate limit retries exhausted")


if __name__ == "__main__":
    redo = "--redo" in sys.argv
    only = sys.argv[sys.argv.index("--only") + 1] if "--only" in sys.argv else None
    limit = int(sys.argv[sys.argv.index("--limit") + 1]) if "--limit" in sys.argv else 999
    results = json.loads(RESULTS.read_text()) if RESULTS.exists() and not redo else {}
    ran = 0
    for item in EVAL_SET:
        if only and not item["id"].startswith(only):
            continue
        if item["id"] in results and not only:
            continue
        if item["expect"].get("number", 0) is None:
            print(f"SKIP {item['id']}: fill in the expected number in eval_set.py")
            continue
        if ran >= limit:
            break
        print(f"\n== {item['id']}: {item['question']}")
        try:
            answer, trace = run_item(item)
        except Exception as e:
            print(f"  ERROR (not saved): {e}")
            continue
        ok, notes, cited, retrieved = grade(item, answer, trace)
        results[item["id"]] = {"category": item["category"], "question": item["question"],
                               "answer": answer, "passed": ok, "notes": notes,
                               "tools": [t["tool"] for t in trace],
                               "cited_chunks": cited, "retrieved_chunks": retrieved}
        RESULTS.write_text(json.dumps(results, indent=2))
        print(("  PASS" if ok else "  FAIL") + (f"  {notes}" if notes else ""))
        ran += 1
        time.sleep(15)  # stay inside the free-tier rate limits

    # ---- summary ----
    print("\n================ SUMMARY ================")
    by_cat = {}
    for r in results.values():
        c = by_cat.setdefault(r["category"], [0, 0])
        c[0] += r["passed"]
        c[1] += 1
    for cat, (p, n) in by_cat.items():
        print(f"{cat:10s} {p}/{n} passed")
    total_p = sum(r["passed"] for r in results.values())
    print(f"{'TOTAL':10s} {total_p}/{len(results)} passed")
    unverified = [i["id"] for i in EVAL_SET if "number" in i["expect"] and i["expect"]["number"] is not None
                  and not i.get("verified") and i["id"] in results]
    if unverified:
        print(f"\nWARNING: {len(unverified)} numeric answer(s) not hand-verified yet: {unverified}")
    for rid, r in results.items():
        if not r["passed"]:
            print(f"\nFAILED {rid}: {r['question']}\n  notes: {r['notes']}\n  answer: {r['answer'][:300]}")