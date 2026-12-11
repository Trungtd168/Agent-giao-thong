from common import (
    build_text, source_refs, make_chunk, run_chunker,
    token_ranges, MAX_TOKENS, OVERLAP_TOKENS
)


def chunk_doc(doc):
    text, spans = build_text(doc)
    ranges = token_ranges(text, MAX_TOKENS, OVERLAP_TOKENS)
    return [
        make_chunk(
            doc, "fixed", i, text[start:end],
            source_refs(spans, start, end)
        )
        for i, (start, end) in enumerate(ranges, 1)
    ]


if __name__ == "__main__":
    run_chunker("fixed", chunk_doc)