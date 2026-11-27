import json

results = json.load(open("data/eval_results.json"))
for rid, r in results.items():
    if not r["passed"]:
        print("=" * 70)
        print(rid, "|", r["question"])
        print("notes:", r["notes"])
        print("tools:", r["tools"])
        print("\nANSWER:\n" + r["answer"])
        print()
        