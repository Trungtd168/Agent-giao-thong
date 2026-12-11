import json
import math
import re
from pathlib import Path
from time import perf_counter

import numpy as np
import torch
from sentence_transformers import SentenceTransformer

ROOT = Path(__file__).resolve().parents[1]
CHUNK_DIR = ROOT / "data" / "chunks"
TEST_FILE = ROOT / "evaluation" / "retrieval_test_v1.json"
RESULT_FILE = ROOT / "evaluation" / "chunking_results_token_v1.json"

MODEL_NAME = "BAAI/bge-m3"
BATCH_SIZE = 4
TOP_K = 10
KS = (1, 3, 5, 10)


def load_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def normalize(text):
    return re.sub(r"\s+", " ", text).strip().casefold()


def is_relevant(chunk, test):
    text = normalize(chunk["text"])
    return any(
        chunk["document_id"] == item["document_id"]
        and normalize(item["anchor"]) in text
        for item in test["relevant"]
    )


def dcg(values):
    return sum(value / math.log2(i + 2) for i, value in enumerate(values))


def encode(model, texts):
    return model.encode(
        texts, batch_size=BATCH_SIZE,
        normalize_embeddings=True,
        convert_to_numpy=True, show_progress_bar=True
    )


def evaluate(chunks, tests, model, query_vectors):
    started = perf_counter()
    vectors = encode(model, [c["text"] for c in chunks])
    embedding_seconds = perf_counter() - started

    hits = {k: 0.0 for k in KS}
    recalls = {k: 0.0 for k in KS}
    mrr = ndcg = covered = search_seconds = 0.0
    details = []

    for test, query in zip(tests, query_vectors):
        relevant = np.array(
            [is_relevant(chunk, test) for chunk in chunks], dtype=bool
        )
        total = int(relevant.sum())
        covered += total > 0

        started = perf_counter()
        ranking = np.argsort(-(vectors @ query))[:TOP_K]
        search_seconds += perf_counter() - started
        found = relevant[ranking].astype(int).tolist()

        for k in KS:
            hits[k] += int(any(found[:k]))
            recalls[k] += sum(found[:k]) / total if total else 0.0

        first = next((i + 1 for i, value in enumerate(found) if value), None)
        mrr += 1 / first if first else 0.0
        ideal = [1] * min(total, TOP_K)
        ndcg += dcg(found) / dcg(ideal) if ideal else 0.0

        details.append({
            "id": test["id"],
            "query": test["query"],
            "relevant_chunks": total,
            "first_relevant_rank": first,
            "top_chunk_ids": [chunks[i]["chunk_id"] for i in ranking]
        })

    n = len(tests)
    counts = [chunk["token_count"] for chunk in chunks]
    return {
        "chunks": len(chunks),
        "avg_tokens": round(float(np.mean(counts)), 1),
        "max_tokens": max(counts),
        "coverage": round(covered / n, 4),
        **{f"hit@{k}": round(hits[k] / n, 4) for k in KS},
        **{f"recall@{k}": round(recalls[k] / n, 4) for k in KS},
        "mrr@10": round(mrr / n, 4),
        "ndcg@10": round(ndcg / n, 4),
        "embedding_seconds": round(embedding_seconds, 2),
        "search_ms_per_query": round(search_seconds * 1000 / n, 3),
        "details": details
    }


def main():
    tests = load_json(TEST_FILE)
    if not tests:
        raise ValueError("Bộ test rỗng")

    device = "cuda" if torch.cuda.is_available() else "cpu"
    print(f"Model: {MODEL_NAME} | Device: {device} | Tests: {len(tests)}")
    model = SentenceTransformer(MODEL_NAME, device=device)

    # Đủ chỗ cho chunk 512 token và special tokens.
    model.max_seq_length = 1024
    query_vectors = encode(model, [test["query"] for test in tests])
    results = {}

    for method in ("fixed", "recursive", "legal"):
        chunks = load_json(CHUNK_DIR / f"{method}_chunks.json")
        if not chunks or any("token_count" not in c for c in chunks):
            raise ValueError(f"{method}: cần tạo lại chunk theo token")
        if max(c["token_count"] for c in chunks) > 512:
            raise ValueError(f"{method}: có chunk vượt 512 token")

        print(f"\n=== {method.upper()} ===")
        results[method] = evaluate(chunks, tests, model, query_vectors)
        for key, value in results[method].items():
            if key != "details":
                print(f"{key}: {value}")

    RESULT_FILE.write_text(json.dumps({
        "model": MODEL_NAME,
        "device": device,
        "batch_size": BATCH_SIZE,
        "test_file": TEST_FILE.name,
        "results": results
    }, ensure_ascii=False, indent=2), encoding="utf-8")

    print("\n=== SUMMARY ===")
    print(
        f"{'Method':<12} {'Coverage':>9} {'Hit@1':>8} {'Hit@5':>8} "
        f"{'Hit@10':>8} {'MRR@10':>8} {'nDCG@10':>9}"
    )
    for method, result in results.items():
        print(
            f"{method:<12} {result['coverage']:>9.4f} "
            f"{result['hit@1']:>8.4f} {result['hit@5']:>8.4f} "
            f"{result['hit@10']:>8.4f} {result['mrr@10']:>8.4f} "
            f"{result['ndcg@10']:>9.4f}"
        )
    print(f"Saved: {RESULT_FILE}")


if __name__ == "__main__":
    main()