import json
import sqlite3
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import agent

DB_PATH = "data/audit.db"
Path("data").mkdir(exist_ok=True)


def _connect():
    con = sqlite3.connect(DB_PATH)
    con.execute(
        "CREATE TABLE IF NOT EXISTS audit ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, model TEXT, question TEXT, "
        "tool_calls TEXT, answer TEXT, seconds REAL)"
    )
    return con


def _summarize(name, result):
    if name == "search_filing":  # store which chunks were retrieved, not the full text
        return [{"section": p["section"], "chunk": p["chunk"]} for p in result.get("passages", [])]
    return result


def logged_run(question):
    """Run the agent, record every tool call, and save everything to the audit database."""
    trace = []
    originals = dict(agent.REGISTRY)

    def make_wrapper(name, fn):
        def wrapper(**kwargs):
            result = fn(**kwargs)
            trace.append({"tool": name, "args": kwargs, "result": _summarize(name, result)})
            return result
        return wrapper

    for name, fn in originals.items():
        agent.REGISTRY[name] = make_wrapper(name, fn)
    start = time.time()
    try:
        answer = agent.run(question)
    finally:
        agent.REGISTRY.update(originals)
    seconds = round(time.time() - start, 2)

    con = _connect()
    con.execute(
        "INSERT INTO audit (ts, model, question, tool_calls, answer, seconds) VALUES (?,?,?,?,?,?)",
        (datetime.now(timezone.utc).isoformat(), agent.MODEL, question, json.dumps(trace), answer, seconds),
    )
    con.commit()
    con.close()
    return answer, trace


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--show":
        con = _connect()
        rows = con.execute("SELECT id, ts, question, tool_calls, answer FROM audit ORDER BY id DESC LIMIT 5")
        for rid, ts, q, calls, ans in rows:
            tools = [t["tool"] for t in json.loads(calls)]
            print(f"#{rid}  {ts}\n  Q: {q}\n  tools: {tools}\n  A: {ans[:200]}\n")
    else:
        q = " ".join(sys.argv[1:]) or "What was Morgan Stanley's revenue in 2025?"
        answer, trace = logged_run(q)
        print("\n" + answer)
        print(f"\n(logged {len(trace)} tool call(s) to {DB_PATH})")
        