import unittest
from agent.speed_question import clarify_speed


class SpeedQuestionTest(unittest.TestCase):
    def test_missing_speed_preserves_verified_answer_and_asks(self):
        answer = clarify_speed("Giới hạn 60 km/h.", ["source-1"], None)
        self.assertEqual(answer["status"], "partial")
        self.assertIn("60 km/h", answer["answer"])
        self.assertIn("bao nhiêu km/h?", answer["answer"])
        self.assertEqual(answer["citations"], ["source-1"])
        self.assertIsNone(answer["fine"])

    def test_known_speed_continues_to_penalty_lookup(self):
        self.assertIsNone(clarify_speed("Giới hạn 60 km/h.", ["source-1"], 70))

    def test_missing_source_does_not_assert_limit(self):
        answer = clarify_speed("Giới hạn 60 km/h.", [], None)
        self.assertEqual(answer["status"], "insufficient_evidence")
        self.assertNotIn("60", answer["answer"])
