import sys

import chromadb
from chromadb.utils import embedding_functions

query = " ".join(sys.argv[1:]) or "What are the main risks from market volatility?"

embed_fn = embedding_functions.DefaultEmbeddingFunction()
col = chromadb.PersistentClient(path="data/chroma").get_collection("filings", embedding_function=embed_fn)

results = col.query(query_texts=[query], n_results=3)

print(f"\nQuestion: {query}\n")
for doc, meta, dist in zip(results["documents"][0], results["metadatas"][0], results["distances"][0]):
    print(f"--- {meta['source']} | {meta['item']} | chunk {meta['chunk']} | distance {dist:.3f}")
    print(doc[:500], "...\n")