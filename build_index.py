import re
from pathlib import Path

import chromadb
from chromadb.utils import embedding_functions

TEXT_DIR = Path("data/text")
DB_DIR = "data/chroma"
CHUNK_WORDS = 250
OVERLAP_WORDS = 50

# Matches headings like "Item 1A. Risk Factors" (used by many companies)
ITEM_RE = re.compile(r"^Item\s+\d+[A-C]?\.?", re.IGNORECASE)

# Matches plain headings (used by Morgan Stanley's 10-K)
HEADINGS = {
    "business",
    "risk factors",
    "unresolved staff comments",
    "cybersecurity",
    "properties",
    "legal proceedings",
    "mine safety disclosures",
    "management's discussion and analysis of financial condition and results of operations",
    "quantitative and qualitative disclosures about risk",
    "financial statements and supplementary data",
    "notes to consolidated financial statements",
    "controls and procedures",
    "executive officers of morgan stanley",
    "market for registrant's common equity, related stockholder matters and issuer purchases of equity securities",
}


def is_heading(line: str) -> bool:
    norm = line.replace("’", "'").strip().lower().rstrip(".")
    if norm in HEADINGS:
        return True
    return bool(ITEM_RE.match(line.strip())) and len(line) < 120


def make_chunks(text: str):
    """Split text into ~250-word chunks, remembering which section each came from."""
    chunks, words = [], []
    section = chunk_section = "Front matter"
    for line in text.splitlines():
        if is_heading(line):
            section = line.strip()
        if not words:
            chunk_section = section
        words.extend(line.split())
        if len(words) >= CHUNK_WORDS:
            chunks.append((chunk_section, " ".join(words)))
            words = words[-OVERLAP_WORDS:]  # overlap so ideas aren't cut in half
            chunk_section = section
    if len(words) > OVERLAP_WORDS:
        chunks.append((chunk_section, " ".join(words)))
    return chunks


if __name__ == "__main__":
    print("Loading embedding model...")
    embed_fn = embedding_functions.DefaultEmbeddingFunction()  # MiniLM-L6-v2 via ONNX

    client = chromadb.PersistentClient(path=DB_DIR)
    try:
        client.delete_collection("filings")  # rebuild from scratch each run
    except Exception:
        pass
    col = client.create_collection("filings", embedding_function=embed_fn)

    for path in sorted(TEXT_DIR.glob("*.txt")):
        ticker = path.stem.split("_")[0]
        chunks = make_chunks(path.read_text(encoding="utf-8"))
        print(f"{path.name}: {len(chunks)} chunks")
        ids = [f"{path.stem}-{i}" for i in range(len(chunks))]
        texts = [c[1] for c in chunks]
        metas = [
            {"source": path.name, "ticker": ticker, "item": c[0], "chunk": i}
            for i, c in enumerate(chunks)
        ]
        for start in range(0, len(ids), 100):  # chroma embeds each batch as it is added
            end = start + 100
            col.add(ids=ids[start:end], documents=texts[start:end], metadatas=metas[start:end])
            print(f"  embedded {min(end, len(ids))}/{len(ids)}")

    print(f"Done. {col.count()} chunks stored in {DB_DIR}")
    labels = sorted({m["item"] for m in col.get()["metadatas"]})
    print(f"\nSection labels found ({len(labels)}):")
    for label in labels:
        print("  -", label[:90])