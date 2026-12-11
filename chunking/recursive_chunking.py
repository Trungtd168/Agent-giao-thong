from common import (
    build_text, source_refs, make_chunk, run_chunker,
    token_count, token_ranges, MAX_TOKENS, OVERLAP_TOKENS
)

SEPARATORS = ["\n\n", "\n", ". ", "; ", ", ", " "]
BASE_TOKENS = MAX_TOKENS - OVERLAP_TOKENS


def split_ranges(text, offset=0, level=0):
    if not text.strip():
        return []
    if token_count(text) <= BASE_TOKENS:
        return [(offset, offset + len(text))]
    if level == len(SEPARATORS):
        return [
            (offset + a, offset + b)
            for a, b in token_ranges(text, BASE_TOKENS)
        ]

    sep = SEPARATORS[level]
    pieces, position = [], 0

    while position < len(text):
        found = text.find(sep, position)
        end = len(text) if found == -1 else found + len(sep)
        pieces.append((position, end))
        position = end

    if len(pieces) <= 1:
        return split_ranges(text, offset, level + 1)

    result = []
    current = None

    for start, end in pieces:
        if token_count(text[start:end]) > BASE_TOKENS:
            if current is not None:
                result.append((offset + current[0], offset + current[1]))
                current = None
            result.extend(split_ranges(text[start:end], offset + start, level + 1))
        elif current is None:
            current = (start, end)
        elif token_count(text[current[0]:end]) <= BASE_TOKENS:
            current = (current[0], end)
        else:
            result.append((offset + current[0], offset + current[1]))
            current = (start, end)

    if current is not None:
        result.append((offset + current[0], offset + current[1]))
    return result


def chunk_doc(doc):
    text, spans = build_text(doc)
    ranges = split_ranges(text)
    chunks = []
    previous_end = None

    for start, end in ranges:
        if not text[start:end].strip():
            continue

        expanded_start = start
        if previous_end is not None:
            tail_ranges = token_ranges(
                text[:start], OVERLAP_TOKENS, overlap=0
            )
            if tail_ranges:
                expanded_start = tail_ranges[-1][0]

        # Giảm overlap nếu đoạn hoàn chỉnh vượt giới hạn.
        if token_count(text[expanded_start:end]) > MAX_TOKENS:
            expanded_start = start

        chunks.append(make_chunk(
            doc, "recursive", len(chunks) + 1,
            text[expanded_start:end],
            source_refs(spans, expanded_start, end)
        ))
        previous_end = end

    return chunks


if __name__ == "__main__":
    run_chunker("recursive", chunk_doc)