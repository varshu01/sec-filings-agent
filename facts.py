import json
import sys
import time
from datetime import date
from pathlib import Path

import requests

from download_filings import HEADERS, get_cik

FACTS_DIR = Path("data/facts")
FACTS_DIR.mkdir(parents=True, exist_ok=True)

# Friendly metric name -> SEC XBRL tags to try, in order.
# If a metric comes back "not found", run:  python facts.py search <word>
METRICS = {
    "revenue": ["Revenues", "RevenuesNetOfInterestExpense"],
    "net_income": ["NetIncomeLoss"],
    "net_income_to_common": ["NetIncomeLossAvailableToCommonStockholdersBasic"],
    "diluted_eps": ["EarningsPerShareDiluted"],
    "basic_eps": ["EarningsPerShareBasic"],
    "total_assets": ["Assets"],
    "total_equity": ["StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"],
    "shareholders_equity": ["StockholdersEquity"],
}


def load_facts(ticker: str) -> dict:
    path = FACTS_DIR / f"{ticker.upper()}.json"
    if not path.exists():
        cik = get_cik(ticker)
        time.sleep(0.2)
        url = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"
        resp = requests.get(url, headers=HEADERS, timeout=90)
        resp.raise_for_status()
        path.write_text(resp.text, encoding="utf-8")
    return json.loads(path.read_text(encoding="utf-8"))


def get_metric(ticker: str, metric: str, fiscal_year: int) -> dict:
    """Return one annual figure straight from SEC data, with its source."""
    metric = metric.lower()
    if metric not in METRICS:
        return {"error": f"Unknown metric '{metric}'", "available_metrics": list(METRICS)}
    facts = load_facts(ticker)["facts"].get("us-gaap", {})
    for tag in METRICS[metric]:
        item = facts.get(tag)
        if not item:
            continue
        for unit, rows in item["units"].items():
            best = None
            for r in rows:
                if r.get("form") != "10-K" or r.get("fp") != "FY":
                    continue
                end = date.fromisoformat(r["end"])
                if end.year != int(fiscal_year):
                    continue
                if "start" in r:  # flow items must cover a full year
                    days = (end - date.fromisoformat(r["start"])).days
                    if not 350 <= days <= 380:
                        continue
                if best is None or r["filed"] > best["filed"]:
                    best = r  # prefer the most recently filed value
            if best:
                return {
                    "ticker": ticker.upper(),
                    "metric": metric,
                    "fiscal_year": int(fiscal_year),
                    "value": best["val"],
                    "unit": unit,
                    "period_end": best["end"],
                    "source": f"SEC XBRL us-gaap:{tag}, 10-K filed {best['filed']}, accession {best['accn']}",
                }
    return {"error": f"No annual 10-K value found for {ticker} {metric} FY{fiscal_year}"}


def calculate(operation: str, a: float, b: float) -> dict:
    """Exact arithmetic. percent_change goes from a to b."""
    if operation == "percent_change":
        if a == 0:
            return {"error": "Cannot compute percent change from zero"}
        return {"operation": operation, "a": a, "b": b, "result": round((b - a) / abs(a) * 100, 2), "unit": "percent"}
    if operation == "difference":
        return {"operation": operation, "a": a, "b": b, "result": b - a}
    if operation == "ratio":
        if b == 0:
            return {"error": "Cannot divide by zero"}
        return {"operation": operation, "a": a, "b": b, "result": round(a / b, 4)}
    return {"error": f"Unknown operation '{operation}'. Use percent_change, difference, or ratio."}


if __name__ == "__main__":
    # Helper:  python facts.py search "net income"
    if len(sys.argv) >= 3 and sys.argv[1] == "search":
        word = " ".join(sys.argv[2:]).lower()
        facts = load_facts("MS")["facts"].get("us-gaap", {})
        hits = []
        for tag, v in facts.items():
            label = v.get("label") or ""  # some tags have no label (null in the SEC data)
            if word in tag.lower() or word in label.lower():
                hits.append((tag, label))
        for tag, label in hits[:30]:
            print(f"{tag}  --  {label}")
        print(f"({len(hits)} matches)")
    else:
        print(get_metric("MS", "revenue", 2025))
        print(get_metric("MS", "net_income", 2025))