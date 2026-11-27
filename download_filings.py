import time
from pathlib import Path

import requests

# The SEC requires you to identify yourself. Put YOUR name and email here.
HEADERS = {"User-Agent": "Varsha Hunjan varshahunjanwork@gmail.com"}

TICKERS = ["MS"]  # start with one company: Morgan Stanley

RAW_DIR = Path("data/raw")
RAW_DIR.mkdir(parents=True, exist_ok=True)


def get_cik(ticker: str) -> str:
    """Look up the company's SEC ID (CIK) from its stock ticker."""
    url = "https://www.sec.gov/files/company_tickers.json"
    data = requests.get(url, headers=HEADERS, timeout=30).json()
    for item in data.values():
        if item["ticker"].upper() == ticker.upper():
            return str(item["cik_str"]).zfill(10)
    raise ValueError(f"Ticker {ticker} not found")


def latest_10k(cik: str) -> dict:
    """Find the most recent 10-K filing for this company."""
    url = f"https://data.sec.gov/submissions/CIK{cik}.json"
    recent = requests.get(url, headers=HEADERS, timeout=30).json()["filings"]["recent"]
    for i, form in enumerate(recent["form"]):
        if form == "10-K":
            return {
                "accession": recent["accessionNumber"][i],
                "document": recent["primaryDocument"][i],
                "date": recent["filingDate"][i],
            }
    raise ValueError("No 10-K found")


def download(ticker: str) -> Path:
    cik = get_cik(ticker)
    time.sleep(0.2)  # be polite to the SEC servers
    filing = latest_10k(cik)
    time.sleep(0.2)
    acc = filing["accession"].replace("-", "")
    url = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc}/{filing['document']}"
    print(f"Downloading {ticker} 10-K filed {filing['date']}\n  {url}")
    html = requests.get(url, headers=HEADERS, timeout=60).text
    out = RAW_DIR / f"{ticker}_10K_{filing['date']}.html"
    out.write_text(html, encoding="utf-8")
    print(f"Saved {out} ({len(html):,} characters)")
    return out


if __name__ == "__main__":
    for t in TICKERS:
        download(t)