import json
import unittest
from copy import deepcopy
from pathlib import Path

from jsonschema import ValidationError

from agent.contracts import normalize_request, validate_response


class ContractTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases = json.loads((Path(__file__).parent / "fixtures/contract_cases.json").read_text())

    def test_five_spec_scenarios(self):
        self.assertEqual(len(self.cases), 5)
        for case in self.cases:
            with self.subTest(case=case["id"]):
                validate_response(case["output"], case["input"])

    def test_default_date_uses_vietnam_timezone(self):
        request = {"schema_version": 1, "question": "Biển này là gì?", "asked_at": "2026-12-09T18:00:00Z"}
        result = normalize_request(request)
        self.assertEqual(result["situation_date"], "2026-12-10")
        self.assertEqual(result["vehicle_type"], "car")
        self.assertNotIn("vehicle_type", request)
        request["situation_date"] = "2025-01-01"
        self.assertEqual(normalize_request(request)["situation_date"], "2025-01-01")

    def test_invalid_dates_confidences_and_event_bounds(self):
        for field, value in (("asked_at", "2026-12-10T12:00:00"), ("situation_date", "2026-02-30")):
            request = deepcopy(self.cases[1]["input"])
            request[field] = value
            with self.assertRaises(ValidationError):
                normalize_request(request)
        request = deepcopy(self.cases[1]["input"])
        request["sign_events"][0]["candidates"][0]["confidence"] = 1.1
        with self.assertRaises(ValidationError):
            normalize_request(request)
        request["sign_events"][0]["candidates"][0]["confidence"] = 0.9
        request["sign_events"][0]["end_s"] = 0
        with self.assertRaises(ValueError):
            normalize_request(request)

    def test_answer_requires_source_and_applicable_version(self):
        case = deepcopy(self.cases[0])
        case["output"]["claims"][0]["sources"][0]["valid_to"] = case["output"]["applies_on"]
        with self.assertRaises(ValueError):
            validate_response(case["output"], case["input"])
        case["output"]["claims"][0]["sources"] = []
        with self.assertRaises(ValidationError):
            validate_response(case["output"], case["input"])

    def test_fine_needs_penalty_evidence(self):
        case = deepcopy(self.cases[1])
        # Synthetic amounts test the contract, not a legal penalty.
        fine = {"lower": 1, "upper": 2, "currency": "VND", "behavior": "fixture",
                "vehicle_type": "car", "subject": "fixture", "applies_on": "2026-12-10",
                "conditions": ["fixture"], "claim_ids": ["meaning"]}
        case["output"]["fines"] = [fine]
        with self.assertRaises(ValueError):
            validate_response(case["output"], case["input"])
        penalty = deepcopy(case["output"]["claims"][0])
        penalty.update(claim_id="penalty", kind="penalty")
        case["output"]["claims"].append(penalty)
        fine["claim_ids"] = ["penalty"]
        validate_response(case["output"], case["input"])
        fine["lower"] = 3
        with self.assertRaises(ValueError):
            validate_response(case["output"], case["input"])

    def test_camera_fine_requires_both_evidence_groups(self):
        case = deepcopy(self.cases[1])
        case["output"]["claims"][0]["kind"] = "penalty"
        case["output"]["fines"] = [{"lower": 1, "upper": 2, "currency": "VND", "behavior": "fixture",
            "vehicle_type": "car", "subject": "fixture", "applies_on": "2026-12-10",
            "conditions": ["fixture"], "claim_ids": ["meaning"]}]
        with self.assertRaises(ValueError):
            validate_response(case["output"], case["input"])

    def test_unknown_event_cannot_be_selected(self):
        case = deepcopy(self.cases[1])
        case["output"]["trace"]["selected_event_id"] = "invented"
        with self.assertRaises(ValueError):
            validate_response(case["output"], case["input"])
