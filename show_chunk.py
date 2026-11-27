import sys

import chromadb
from chromadb.utils import embedding_functions

col = chromadb.PersistentClient(path="data/chroma").get_collection(
    "filings", embedding_function=embedding_functions.DefaultEmbeddingFunction())
for n in sys.argv[1:]:
    r = col.get(where={"chunk": int(n)})
    for doc, meta in zip(r["documents"], r["metadatas"]):
        print(f"=== chunk {n} | {meta['item']} ===\n{doc}\n")