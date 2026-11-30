import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from src.behavior_pattern_mining.evaluation.switchbot_formal_inputs import (
    FILES, REUSE_DEPENDENCIES, _verification_ast, reuse_verification, verify,
)
from src.behavior_pattern_mining.generation_release import sha256


class SwitchBotFormalInputTests(unittest.TestCase):
    def test_reuse_comparison_ignores_only_reuse_metadata_and_rejects_verifier_changes(self):
        with tempfile.TemporaryDirectory() as tmp:
            old, new = Path(tmp) / "old.py", Path(tmp) / "new.py"
            old.write_text("REUSE_DEPENDENCIES = frozenset()\ndef verify(path):\n    return path\ndef reuse_verification():\n    return 1\n")
            new.write_text("REUSE_DEPENDENCIES = frozenset({'x'})\ndef verify(path):\n    return path\ndef reuse_verification():\n    return 2\n")
            self.assertEqual(_verification_ast(old), _verification_ast(new))
            new.write_text("REUSE_DEPENDENCIES = frozenset({'x'})\ndef verify(path):\n    return None\ndef reuse_verification():\n    return 2\n")
            self.assertNotEqual(_verification_ast(old), _verification_ast(new))

    def test_verified_inputs_can_be_rebound_to_a_compatible_release(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            source = root / "old/source/src/behavior_pattern_mining/evaluation/switchbot_formal_inputs.py"
            source.parent.mkdir(parents=True)
            import src.behavior_pattern_mining.evaluation.switchbot_formal_inputs as module
            source.write_text(Path(module.__file__).read_text())
            origin_record = root / "old/record.json"
            origin_record.write_text(json.dumps({"release": "old", "files": {}}))
            protocol = {"release_scope": "downstream_generation", "selection_parent_sha256": "parent",
                        "protocol_id": "downstream", "aruba": {}}
            files = {name: "same-hash" for name in REUSE_DEPENDENCIES}
            origin = {"sha256": "old", "payload": {"protocol": protocol, "files": files.copy()}}
            child = {"sha256": "new", "payload": {"protocol": protocol,
                      "files": {**files, "src/a.py": "different-hash"}}}
            target = root / "downstream/verification.json"
            with (patch("src.behavior_pattern_mining.generation_release.check_release", return_value=origin),
                  patch.object(module, "verify", return_value={"validated": True})):
                self.assertEqual(reuse_verification(root, target, child, root / "old/freeze.json", origin_record),
                                 {"validated": True})
                self.assertEqual(json.loads(target.read_text())["reused_from_release"], "old")
                child["payload"]["files"][next(iter(REUSE_DEPENDENCIES))] = "changed"
                with self.assertRaisesRegex(ValueError, "preparation code changed"):
                    reuse_verification(root, root / "downstream/other.json", child, root / "old/freeze.json", origin_record)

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
