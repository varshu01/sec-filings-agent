import os
import sys

import chromadb
from chromadb.utils import embedding_functions
from dotenv import load_dotenv
from groq import Groq

load_dotenv()
client = Groq(api_key=os.environ["GROQ_API_KEY"])
MODEL = "openai/gpt-oss-120b"  # if rejected, try "llama-3.1-8b-instant"

embed_fn = embedding_functions.DefaultEmbeddingFunction()
col = chromadb.PersistentClient(path="data/chroma").get_collection("filings", embedding_function=embed_fn)

SYSTEM_PROMPT = """You are a financial filings assistant. You answer questions using ONLY the numbered
sources provided from SEC filings.

Rules:
1. Every factual claim must end with a citation like [1] or [2][3] pointing to the source number.
2. If the sources do not contain the answer, reply exactly: "I could not find this in the provided filings."
3. Never guess or use outside knowledge. Never do arithmetic yourself.
4. You provide information only, not investment advice. If asked whether to buy or sell, decline.
"""


def retrieve(question: str, k: int = 5):
    res = col.query(query_texts=[question], n_results=k)
    return list(zip(res["documents"][0], res["metadatas"][0], res["distances"][0]))


def answer(question: str) -> str:
    hits = retrieve(question)
    context = "\n\n".join(
        f"[{i}] ({meta['ticker']} 10-K, {meta['item']}, chunk {meta['chunk']})\n{doc}"
        for i, (doc, meta, _) in enumerate(hits, start=1)
    )
    resp = client.chat.completions.create(
        model=MODEL,
        temperature=0,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": f"Sources:\n{context}\n\nQuestion: {question}"},
        ],
    )
    text = resp.choices[0].message.content
    text += "\n\nSources used:\n" + "\n".join(
        f"[{i}] {meta['source']} | {meta['item']} | chunk {meta['chunk']}"
        for i, (_, meta, _) in enumerate(hits, start=1)
    )
    return text


if __name__ == "__main__":
    q = " ".join(sys.argv[1:]) or "What are the main risks from market volatility?"
    print(f"\nQuestion: {q}\n")
    print(answer(q))