import re

from common import (
    unique_refs, make_chunk, run_chunker,
    token_count, token_ranges, MAX_TOKENS
)

ARTICLE_RE = re.compile(r"^Điều\s+(\d+[a-zđ]?)\.\s*(.*)$", re.I)
CLAUSE_RE = re.compile(r"^(\d+[a-zđ]?)\.\s+(.+)$", re.I)
POINT_RE = re.compile(r"^([a-zđ])\)\s*(.+)$", re.I)
APPENDIX_RE = re.compile(r"^Phụ\s+lục\s+([A-Z])(?:\s*:\s*(.+))?\s*$", re.I)
ITEM_RE = re.compile(r"^([A-Z])\.?(\d+[a-z]?)(?:\.\s+|\s+)(.+)$", re.I)
SIGN_RE = re.compile(
    r"(?<![\w.])(?:DP|IE|RE|SE|P|W|R|I|S)"
    r"\.\d+[a-z]?(?:\.\d+[a-z]?)*(?!\w|\.\d)"
)


def get_lines(doc):
    lines = []
    for page in doc["pages"]:
        ref = {k: page[k] for k in ("page", "source_page", "source_file")}
        for text in page["text"].splitlines():
            if text.strip():
                lines.append({"text": text.strip(), "ref": ref})
    return lines


def join(lines):
    return "\n".join(line["text"] for line in lines)


def refs(lines):
    return unique_refs([line["ref"] for line in lines])


def split_units(lines, pattern):
    prefix, units = [], []
    current = None
    for line in lines:
        match = pattern.match(line["text"])
        if match:
            current = {"key": match.group(1), "lines": [line]}
            units.append(current)
        elif current is None:
            prefix.append(line)
        else:
            current["lines"].append(line)
    return prefix, units


def emit(chunks, doc, body, context=None, **meta):
    context = context or []
    text = join(context + body)
    if not text:
        return
    if token_count(text) <= MAX_TOKENS:
        chunks.append(make_chunk(
            doc, "legal", len(chunks) + 1, text,
            refs(context + body), **meta
        ))
        return

    header, payload = join(context), join(body)
    budget = MAX_TOKENS - token_count(header) - 8

    while budget > 0:
        ranges = token_ranges(payload, budget)
        texts = [f"{header}\n{payload[a:b]}".strip() for a, b in ranges]
        if all(token_count(part) <= MAX_TOKENS for part in texts):
            break
        budget -= 8
    else:
        raise ValueError(f"Ngữ cảnh quá dài: {doc['document_id']} | {meta}")

    spans, position = [], 0
    for line in body:
        end = position + len(line["text"])
        spans.append((position, end, line["ref"]))
        position = end + 1

    context_refs = refs(context)
    for part, ((start, end), text) in enumerate(zip(ranges, texts), 1):
        part_refs = context_refs + [
            ref for a, b, ref in spans if a < end and b > start
        ]
        chunks.append(make_chunk(
            doc, "legal", len(chunks) + 1, text,
            part_refs, **meta, part=part
        ))


def chunk_article(chunks, doc, article):
    lines = article["lines"]
    title = ARTICLE_RE.match(lines[0]["text"]).group(2)
    meta = {"article": article["key"], "article_title": title}
    amendment = doc["document_type"] == "amendment"

    if amendment:
        meta["amends_document_id"] = "nd168_2024"

    prefix, clauses = split_units(lines[1:], CLAUSE_RE)
    if not clauses:
        emit(chunks, doc, lines[1:], context=lines[:1], **meta)
        return

    article_context = lines[:1] + prefix
    for clause in clauses:
        clause_lines = clause["lines"]
        clause_meta = {**meta, "clause": clause["key"]}

        if amendment:
            clause_meta["target_articles"] = sorted(set(re.findall(
                r"Điều\s+(\d+[a-zđ]?)",
                title + "\n" + join(clause_lines), re.I
            )))

        if token_count(join(article_context + clause_lines)) <= MAX_TOKENS:
            emit(
                chunks, doc, clause_lines,
                context=article_context, **clause_meta
            )
            continue

        point_prefix, points = split_units(clause_lines[1:], POINT_RE)
        if not points:
            if len(clause_lines) > 1:
                emit(
                    chunks, doc, clause_lines[1:],
                    context=article_context + clause_lines[:1],
                    **clause_meta
                )
            else:
                emit(
                    chunks, doc, clause_lines,
                    context=article_context, **clause_meta
                )
            continue

        context = article_context + clause_lines[:1] + point_prefix
        for point in points:
            emit(
                chunks, doc, point["lines"], context=context,
                **clause_meta, point=point["key"].lower()
            )


def chunk_qcvn(doc, lines):
    chunks = []
    appendix_start = next(
        i for i, line in enumerate(lines)
        if APPENDIX_RE.fullmatch(line["text"])
    )

    prefix, articles = split_units(lines[:appendix_start], ARTICLE_RE)
    if prefix:
        emit(chunks, doc, prefix, section_type="preamble")
    for article in articles:
        chunk_article(chunks, doc, article)

    appendix = heading = item_id = None
    body = []

    def flush():
        if not body:
            return

        context = [heading]
        payload = body
        primary_codes = []

        if item_id:
            primary_codes = sorted(set(SIGN_RE.findall(body[0]["text"])))
            if len(body) > 1:
                context = context + body[:1]
                payload = body[1:]

        emit(
            chunks, doc, payload, context=context,
            appendix=appendix, appendix_item=item_id,
            primary_sign_codes=primary_codes,
            section_type="appendix_item" if item_id else "appendix_text"
        )

    for line in lines[appendix_start:]:
        match = APPENDIX_RE.fullmatch(line["text"])
        if match:
            flush()
            appendix = match.group(1).upper()
            heading, item_id, body = line, None, []
            continue

        match = ITEM_RE.fullmatch(line["text"])
        if match and match.group(1).upper() == appendix:
            flush()
            item_id = f"{appendix}.{match.group(2).lower()}"
            body = [line]
        else:
            body.append(line)

    flush()

    for chunk in chunks:
        chunk["sign_codes"] = sorted(set(SIGN_RE.findall(chunk["text"])))
        chunk.setdefault("primary_sign_codes", [])

    return chunks


def chunk_doc(doc):
    lines = get_lines(doc)
    if doc["document_type"] == "qcvn":
        return chunk_qcvn(doc, lines)

    chunks = []
    prefix, articles = split_units(lines, ARTICLE_RE)
    if prefix:
        emit(chunks, doc, prefix, section_type="preamble")
    for article in articles:
        chunk_article(chunks, doc, article)
    return chunks


if __name__ == "__main__":
    run_chunker("legal", chunk_doc)