"""Offline response processing: no inference and no evaluation."""
import json
import unittest

from src.behavior_pattern_mining.llm.formal_generation import (
    InvalidGenerationResponse, IncompleteGenerationResponse, process_formal_response,
)


class FormalResponseProcessingTests(unittest.TestCase):
    def setUp(self):
        self.record = {"パターン名": "x", "ADL系列ラベル": ["Meal"],
                       "解釈の根拠": "observed", "遷移のパターン": ["状態1", "その他"]}
        self.text = json.dumps([self.record], ensure_ascii=False)

    def process(self, text, reason="end_turn"):
        return process_formal_response(text, "Morning", reason, ["状態1", "その他"], True)

    def test_valid_empty_and_fenced_preserve_content(self):
        for raw in (self.text, " \n" + self.text + "\n ", "```json\n" + self.text + "\n```", "```\n[]\n```"):
            processed, _ = self.process(raw)
            self.assertEqual(json.loads(processed), [] if raw.startswith("```\n[]") else [self.record])

    def test_no_inference_or_partial_record_deletion(self):
        invalid = [self.text[:-1], "prefix\n" + self.text, "```json\n" + self.text,
                   json.dumps([self.record, None]), '[{"k":1,"k":2}]',
                   json.dumps([{k:v for k,v in self.record.items() if k != "解釈の根拠"}]),
                   json.dumps([self.record | {"遷移のパターン": ["状態1", "状態999"]}])]
        for value in invalid:
            with self.subTest(value=value), self.assertRaises(InvalidGenerationResponse):
                self.process(value)

    def test_only_confirmed_normal_stop_can_succeed(self):
        with self.assertRaises(IncompleteGenerationResponse):
            self.process("[]", "max_tokens")
        for reason in (None, "tool_use", "stop_sequence", "guardrail_intervened", "content_filtered",
                       "malformed_model_output", "malformed_tool_use", "model_context_window_exceeded", "future"):
            with self.subTest(reason=reason), self.assertRaises(InvalidGenerationResponse):
                self.process("[]", reason)


if __name__ == "__main__":
    unittest.main()
