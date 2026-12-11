import json
import re
from pathlib import Path

import pymupdf


ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "data" / "raw"
OUT_DIR = ROOT / "data" / "processed"

DOCUMENTS = {
    "qcvn41_2024": {
        "document_id": "qcvn41_2024",
        "title": "QCVN 41:2024/BGTVT - Quy chuẩn kỹ thuật quốc gia về báo hiệu đường bộ",
        "document_type": "qcvn",
    },
    "luat_ttatgt_vbhn55_2026": {
        "document_id": "luat_ttatgt_vbhn55_2026",
        "title": "VBHN 55/VBHN-VPQH - Luật Trật tự, an toàn giao thông đường bộ",
        "document_type": "law",
    },
    "nd168_2024_part1": {
        "document_id": "nd168_2024",
        "title": "Nghị định 168/2024/NĐ-CP",
        "document_type": "decree",
        "part": 1,
    },
    "nd168_2024_part2": {
        "document_id": "nd168_2024",
        "title": "Nghị định 168/2024/NĐ-CP",
        "document_type": "decree",
        "part": 2,
    },
    "nd238_2026": {
        "document_id": "nd238_2026",
        "title": "Nghị định 238/2026/NĐ-CP sửa đổi Nghị định 168/2024/NĐ-CP",
        "document_type": "amendment",
    },
}


def clean_text(text):
    skip_prefixes = (
        "Ký bởi:", "Người ký:", "Ngày ký:",
        "Email:", "Cơ quan:", "Thời gian ký:"
    )

    lines = []

    for line in text.replace("\u00a0", " ").replace("\ufeff", "").splitlines():
        line = re.sub(r"[ \t]+", " ", line).strip()

        if not line:
            continue

        if line.startswith(skip_prefixes):
            continue

        if line == "VĂN BẢN QUY PHẠM PHÁP LUẬT":
            continue

        if re.match(r"^\d*\s*CÔNG BÁO/Số", line, re.I):
            continue

        if re.match(r"^\((Xem tiếp|Tiếp theo) Công báo số.*\)$", line, re.I):
            continue

        if re.fullmatch(r"[_\-.]{3,}", line):
            continue

        if re.fullmatch(r"\d{1,4}", line):
            continue

        lines.append(line)

    return "\n".join(lines)


def get_info(pdf_path):
    return DOCUMENTS.get(pdf_path.stem.lower(), {
        "document_id": pdf_path.stem,
        "title": pdf_path.stem,
        "document_type": "unknown",
    })


def parse_pdf(pdf_path):
    info = get_info(pdf_path)
    doc = pymupdf.open(pdf_path)

    pages = []
    empty_pages = []

    for i, page in enumerate(doc, start=1):
        text = clean_text(page.get_text("text", sort=True))

        if not text:
            empty_pages.append(i)
            continue

        pages.append({
            "page": i,
            "source_page": i,
            "source_file": pdf_path.name,
            "text": text,
            "char_count": len(text),
        })

    result = {
        "document_id": info["document_id"],
        "title": info["title"],
        "document_type": info["document_type"],
        "part": info.get("part"),
        "source_files": [pdf_path.name],
        "total_pages": len(doc),
        "text_pages": len(pages),
        "empty_pages_count": len(empty_pages),
        "empty_pages": empty_pages,
        "pages": pages,
    }

    doc.close()
    return result


def merge_nd168(parts):
    parts.sort(key=lambda x: x["part"])

    pages = []
    empty_pages = []
    source_files = []
    offset = 0

    for part in parts:
        source_files.extend(part["source_files"])

        for page in part["pages"]:
            page = page.copy()
            page["page"] = page["source_page"] + offset
            pages.append(page)

        empty_pages.extend(p + offset for p in part["empty_pages"])
        offset += part["total_pages"]

    return {
        "document_id": "nd168_2024",
        "title": "Nghị định 168/2024/NĐ-CP",
        "document_type": "decree",
        "source_files": source_files,
        "total_pages": offset,
        "text_pages": len(pages),
        "empty_pages_count": len(empty_pages),
        "empty_pages": empty_pages,
        "pages": pages,
    }


def save_json(data):
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    path = OUT_DIR / f"{data['document_id']}.json"

    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    print(f"Saved: {path}")
    print(
        f"  Total: {data['total_pages']} | "
        f"Text: {data['text_pages']} | "
        f"Empty: {data['empty_pages_count']}"
    )


def main():
    pdf_files = sorted(RAW_DIR.glob("*.pdf"))

    if not pdf_files:
        print(f"No PDF found in {RAW_DIR}")
        return

    print(f"Found {len(pdf_files)} PDF file(s).")

    nd168_parts = []

    for pdf_path in pdf_files:
        print(f"\nParsing: {pdf_path.name}")
        data = parse_pdf(pdf_path)

        if data["document_id"] == "nd168_2024":
            nd168_parts.append(data)
        else:
            save_json(data)

    if nd168_parts:
        print("\nMerging Nghị định 168...")
        save_json(merge_nd168(nd168_parts))

    print("\nDone!")


if __name__ == "__main__":
    main()