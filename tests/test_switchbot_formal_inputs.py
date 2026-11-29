import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from src.behavior_pattern_mining.evaluation.switchbot_formal_inputs import FILES, verify
from src.behavior_pattern_mining.generation_release import sha256


class SwitchBotFormalInputTests(unittest.TestCase):
    def test_verification_checks_all_prepared_inputs_and_selected_condition(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            inputs = root / "inputs"
            inputs.mkdir()
            for name in (*FILES, "preparation.json"):
                target = inputs / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(name)
            preparation = {"evaluation7_condition": {"manifest": str(root / "selection.json")},
                           "parameters": {"n_states": 15, "hamming_threshold": 0, "smoothing_window_sec": 5}}
            release = {"sha256": "release", "payload": {"protocol": {"aruba": {"smoothing_window_sec": 5}}}}
            selection = {"n_states": 15, "hamming_threshold": 0}
            record = root / "verification.json"
            record.write_text(json.dumps({"release": "release", "input_dir": str(inputs),
                                          "files": {str(inputs / name): sha256(inputs / name)
                                                    for name in (*FILES, "preparation.json")}}))
            with (patch("src.behavior_pattern_mining.evaluation.switchbot_formal_inputs.verify_preparation", return_value=preparation),
                  patch("src.behavior_pattern_mining.llm.formal_generation.validate_selection_manifest", return_value=selection),
                  patch("src.behavior_pattern_mining.evaluation.evaluation7_completion.validate_completion")):
                self.assertEqual(verify(inputs, record, release), preparation)
                (inputs / "state_table.tsv").write_text("tampered")
                with self.assertRaisesRegex(ValueError, "checksum mismatch"):
                    verify(inputs, record, release)


if __name__ == "__main__":
    unittest.main()
