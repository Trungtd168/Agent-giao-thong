import json
from pathlib import Path

from transformers import AutoTokenizer

ROOT = Path(__file__).resolve().parents[1]
INPUT_DIR = ROOT / "data" / "processed"
OUTPUT_DIR = ROOT / "data" / "chunks"
MAX_TOKENS = 512
OVERLAP_TOKENS = 64
TOKENIZER_NAME = "BAAI/bge-m3"
_tokenizer = None


def get_tokenizer():
    global _tokenizer
    if _tokenizer is None:
        _tokenizer = AutoTokenizer.from_pretrained(TOKENIZER_NAME, use_fast=True)
    return _tokenizer


def token_count(text):
    return len(get_tokenizer().encode(text, add_special_tokens=False))


def token_ranges(text, limit=MAX_TOKENS, overlap=0):
    if not 0 <= overlap < limit:
        raise ValueError("Cần 0 <= overlap < limit")

    offsets = get_tokenizer()(
        text, add_special_tokens=False, return_offsets_mapping=True,
        truncation=False
    )["offset_mapping"]
    offsets = [(a, b) for a, b in offsets if b > a]
    ranges = []
    i = 0

    while i < len(offsets):
        j = min(i + limit, len(offsets))
        start, end = offsets[i][0], offsets[j - 1][1]

        # Đếm lại vì tokenize một đoạn riêng có thể khác tokenize toàn văn.
        while token_count(text[start:end]) > limit and j > i + 1:
            j -= 1
            end = offsets[j - 1][1]

        if token_count(text[start:end]) > limit:
            raise ValueError("Không thể chia đoạn theo giới hạn token")

        ranges.append((start, end))
        if j == len(offsets):
            break

        next_i = max(i + 1, j - overlap)
        while next_i < len(offsets) and offsets[next_i][0] <= start:
            next_i += 1
        i = next_i

    return ranges


def load_docs():
    paths = sorted(INPUT_DIR.glob("*.json"))
    if not paths:
        raise FileNotFoundError(f"Không có JSON trong {INPUT_DIR}")
    return [json.loads(p.read_text(encoding="utf-8")) for p in paths]


def build_text(doc):
    parts, spans = [], []
    position = 0

    for page in doc["pages"]:
        text = page["text"].strip()
        if not text:
            continue
        if parts:
            parts.append("\n\n")
            position += 2

        start = position
        parts.append(text)
        position += len(text)
        spans.append({
            "start": start, "end": position,
            "page": page["page"],
            "source_page": page["source_page"],
            "source_file": page["source_file"]
        })

    return "".join(parts), spans


def source_refs(spans, start, end):
    return [
        {k: s[k] for k in ("page", "source_page", "source_file")}
        for s in spans if s["start"] < end and s["end"] > start
    ]


def unique_refs(refs):
    result, seen = [], set()
    for ref in refs:
        key = (ref["source_file"], ref["source_page"])
        if key not in seen:
            seen.add(key)
            result.append(ref)
    return result


def make_chunk(doc, method, index, text, refs, **meta):
    text = text.strip()
    count = token_count(text)
    if not text or count > MAX_TOKENS:
        raise ValueError(f"{method}: chunk rỗng hoặc vượt giới hạn: {count}")

    return {
        "chunk_id": f"{doc['document_id']}_{method}_{index:05d}",
        "document_id": doc["document_id"],
        "document_type": doc["document_type"],
        "title": doc["title"],
        "method": method,
        **meta,
        "text": text,
        "char_count": len(text),
        "token_count": count,
        "source_refs": unique_refs(refs)
    }


def save_chunks(method, chunks):
    if not chunks:
        raise ValueError(f"{method}: không tạo được chunk nào")

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    path = OUTPUT_DIR / f"{method}_chunks.json"
    path.write_text(
        json.dumps(chunks, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    counts = [c["token_count"] for c in chunks]
    print(
        f"{method}: {len(chunks)} chunks | "
        f"avg_tokens={sum(counts) / len(counts):.1f} | "
        f"max_tokens={max(counts)}"
    )
    print(f"Saved: {path}")


def run_chunker(method, chunk_doc):
    chunks = []
    for doc in load_docs():
        result = chunk_doc(doc)
        chunks.extend(result)
        print(f"{doc['document_id']}: {len(result)}")
    save_chunks(method, chunks)