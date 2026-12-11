import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEST_FILE = ROOT / "evaluation" / "retrieval_test_v1.json"
DATA_DIR = ROOT / "data" / "processed"

REQUIRED_FIELDS = {"id", "query", "category", "difficulty", "retrieval_type", "relevant", "reference_answer"}


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def normalize(text):
    return re.sub(r"\s+", " ", text).strip().casefold()


def load_documents():
    docs = {}
    for path in DATA_DIR.glob("*.json"):
        doc = load_json(path)
        docs[doc["document_id"]] = doc
    return docs


def validate_relevant(test_id, relevant, docs):
    errors = []
    doc_id = relevant.get("document_id")
    pages = relevant.get("source_pages", [])
    anchor = relevant.get("anchor", "")

    if not doc_id:
        return [f"{test_id}: thiếu document_id"]

    if doc_id not in docs:
        return [f"{test_id}: không tìm thấy document_id '{doc_id}'"]

    if not pages:
        return [f"{test_id}: thiếu source_pages"]

    if not anchor:
        return [f"{test_id}: thiếu anchor"]

    doc = docs[doc_id]
    page_map = {page["page"]: page["text"] for page in doc["pages"]}

    missing_pages = [p for p in pages if p not in page_map]
    if missing_pages:
        errors.append(f"{test_id}: page không tồn tại trong {doc_id}: {missing_pages}")
        return errors

    text = " ".join(page_map[p] for p in pages)
    if normalize(anchor) not in normalize(text):
        errors.append(f"{test_id}: anchor không tìm thấy trong {doc_id}, page {pages}")

    return errors


def main():
    if not TEST_FILE.exists():
        print(f"Không tìm thấy: {TEST_FILE}")
        sys.exit(1)

    tests = load_json(TEST_FILE)
    docs = load_documents()
    errors = []
    ids = set()

    print(f"Documents : {len(docs)}")
    print(f"Test cases: {len(tests)}\n")

    for i, test in enumerate(tests, start=1):
        test_id = test.get("id", f"test_{i}")

        missing = REQUIRED_FIELDS - test.keys()
        if missing:
            errors.append(f"{test_id}: thiếu field {sorted(missing)}")
            continue

        if test_id in ids:
            errors.append(f"{test_id}: id bị trùng")
        ids.add(test_id)

        if not isinstance(test["relevant"], list) or not test["relevant"]:
            errors.append(f"{test_id}: relevant phải là list và không được rỗng")
            continue

        for relevant in test["relevant"]:
            errors.extend(validate_relevant(test_id, relevant, docs))

    if errors:
        print("VALIDATION FAILED\n")
        for error in errors:
            print(f"[ERROR] {error}")
        print(f"\nTotal errors: {len(errors)}")
        sys.exit(1)

    print("VALIDATION PASSED")
    print(f"Valid tests: {len(tests)}")
    print("Errors     : 0")


if __name__ == "__main__":
    main()