"""Versioned MVP wire contracts. Validation does not verify legal truth."""
import json
import re
from copy import deepcopy
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from jsonschema import Draft202012Validator, FormatChecker


def obj(properties, required=None):
    return {
        "type": "object", "properties": properties,
        "required": list(properties) if required is None else required,
        "additionalProperties": False,
    }


TEXT = {"type": "string", "minLength": 1, "pattern": r"\S"}
DATE = {"type": "string", "format": "date"}
NONNEGATIVE = {"type": "number", "minimum": 0}
STRINGS = {"type": "array", "items": TEXT, "uniqueItems": True}
SIGN = obj({
    "code": TEXT,
    "confidence": {"type": "number", "minimum": 0, "maximum": 1},
    "value": {"type": ["number", "null"], "minimum": 0},
    "supplementary": {"type": "array", "items": TEXT},
})
EVENT = obj({
    "event_id": TEXT, "start_s": NONNEGATIVE, "end_s": NONNEGATIVE,
    "candidates": {"type": "array", "items": SIGN, "minItems": 1},
    "lane": {"type": ["string", "null"]},
    "direction": {"type": ["string", "null"]},
})
INPUT_SCHEMA = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    **obj({
        "schema_version": {"const": 1}, "question": TEXT,
        "asked_at": {"type": "string", "format": "date-time"},
        "situation_date": {"anyOf": [DATE, {"type": "null"}]},
        "vehicle_type": {"enum": ["car", "motorcycle", "other", "unknown"]},
        "question_time_s": {"type": ["number", "null"], "minimum": 0},
        "sign_events": {"type": "array", "items": EVENT},
        "facts": obj({
            "actual_speed_kmh": {"type": ["number", "null"], "minimum": 0},
            "violation_observed": {"type": ["boolean", "null"]},
        }),
    }, ["schema_version", "question", "asked_at"]),
}
SOURCE = obj({
    "document_id": TEXT, "unit_id": TEXT, "snapshot_id": TEXT,
    "source_file": TEXT, "source_page": {"type": "integer", "minimum": 1},
    "source_url": {"type": "string", "format": "uri", "pattern": "^https?://"},
    "quote": TEXT, "valid_from": DATE,
    "valid_to": {"anyOf": [DATE, {"type": "null"}]},
})
CLAIM = obj({
    "claim_id": TEXT, "kind": {"enum": ["law", "sign_meaning", "penalty"]},
    "text": TEXT, "sources": {"type": "array", "items": SOURCE, "minItems": 1},
})
FINE = obj({
    "lower": {"type": "integer", "minimum": 0},
    "upper": {"type": "integer", "minimum": 0},
    "currency": {"const": "VND"}, "behavior": TEXT,
    "vehicle_type": TEXT, "subject": TEXT, "applies_on": DATE,
    "conditions": {"type": "array", "items": TEXT, "minItems": 1},
    "claim_ids": {"type": "array", "items": TEXT, "minItems": 1, "uniqueItems": True},
})
OUTPUT_SCHEMA = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    **obj({
        "schema_version": {"const": 1},
        "status": {"enum": ["answered", "partial", "clarify", "insufficient_evidence"]},
        "answer": TEXT, "applies_on": DATE, "missing_facts": STRINGS,
        "claims": {"type": "array", "items": CLAIM},
        "fines": {"type": "array", "items": FINE},
        "trace": obj({
            "selected_event_id": {"type": ["string", "null"]},
            "candidate_event_ids": STRINGS,
            "reason": TEXT,
            "retrieval_state": {"enum": ["online", "verified_local", "unavailable", "conflict"]},
        }),
    }),
}


FORMATS = FormatChecker()


@FORMATS.checks("date-time", raises=ValueError)
def _timestamp(value):
    if not isinstance(value, str):
        return True  # The type validator supplies the error.
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}[Tt]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:[Zz]|[+-]\d{2}:\d{2})", value):
        return False
    return datetime.fromisoformat(value.upper().replace("Z", "+00:00")).utcoffset() is not None


def _validate(schema, value):
    json.dumps(value, allow_nan=False)  # NaN/Infinity are not JSON numbers.
    Draft202012Validator(schema, format_checker=FORMATS).validate(value)


def normalize_request(value):
    """Resolve defaults from the supplied timestamp, never from the host clock."""
    _validate(INPUT_SCHEMA, value)
    result = deepcopy(value)
    if not result.get("situation_date"):
        asked_at = datetime.fromisoformat(value["asked_at"].upper().replace("Z", "+00:00"))
        result["situation_date"] = asked_at.astimezone(ZoneInfo("Asia/Ho_Chi_Minh")).date().isoformat()
    result.setdefault("vehicle_type", "car")
    result.setdefault("question_time_s", None)
    result.setdefault("sign_events", [])
    result.setdefault("facts", {"actual_speed_kmh": None, "violation_observed": None})
    ids = [event["event_id"] for event in result["sign_events"]]
    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate event_id")
    if result["sign_events"] and result["question_time_s"] is None:
        raise ValueError("Sign events require a clip question_time_s")
    for event in result["sign_events"]:
        if event["end_s"] < event["start_s"]:
            raise ValueError("Event end_s precedes start_s")
    return result


def validate_response(value, request):
    """Check structure, dates and references; source review remains separate."""
    request = normalize_request(request)
    _validate(OUTPUT_SCHEMA, value)
    applies_on = value["applies_on"]
    if applies_on != request["situation_date"]:
        raise ValueError("Response uses a different situation date")
    claims = {claim["claim_id"]: claim for claim in value["claims"]}
    if len(claims) != len(value["claims"]):
        raise ValueError("Duplicate claim_id")
    for claim in claims.values():
        for source in claim["sources"]:
            # Half-open intervals: the old version stops on the amendment date.
            if not source["valid_from"] <= applies_on or (
                source["valid_to"] is not None and applies_on >= source["valid_to"]
            ):
                raise ValueError("Source is not applicable on the situation date")
    if value["status"] in {"answered", "partial"} and not claims:
        raise ValueError("An answer needs at least one supported claim")
    if value["status"] in {"partial", "clarify"} and not value["missing_facts"]:
        raise ValueError("Partial/clarify must identify missing facts")
    if value["status"] == "answered" and value["missing_facts"]:
        raise ValueError("An answered response cannot have missing facts")
    if value["status"] in {"clarify", "insufficient_evidence"} and value["fines"]:
        raise ValueError("Unresolved evidence cannot produce a fine")
    for fine in value["fines"]:
        if fine["lower"] > fine["upper"] or fine["applies_on"] != applies_on:
            raise ValueError("Invalid fine interval or date")
        if fine["vehicle_type"] != request["vehicle_type"]:
            raise ValueError("Fine is for a different vehicle type")
        if any(key not in claims or claims[key]["kind"] != "penalty" for key in fine["claim_ids"]):
            raise ValueError("Fine must link to penalty evidence")
    event_ids = {event["event_id"] for event in request["sign_events"]}
    trace = value["trace"]
    if not set(trace["candidate_event_ids"]) <= event_ids:
        raise ValueError("Unknown event in trace")
    selected = trace["selected_event_id"]
    if selected is not None and selected not in trace["candidate_event_ids"]:
        raise ValueError("Selected event must be one of the candidates")
    if selected is not None and value["fines"] and not any(
        claim["kind"] == "sign_meaning" for claim in claims.values()
    ):
        raise ValueError("A camera-linked fine also needs sign-meaning evidence")
    return value


if __name__ == "__main__":
    path = Path(__file__).resolve().parents[1] / "tests/fixtures/contract_cases.json"
    cases = json.loads(path.read_text(encoding="utf-8"))
    for case in cases:
        validate_response(case["output"], case["input"])
    print(f"Validated {len(cases)} contract scenarios (not legal review).")
