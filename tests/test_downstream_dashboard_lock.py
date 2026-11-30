import subprocess
from pathlib import Path
import unittest
from unittest.mock import patch
from tempfile import TemporaryDirectory
import json

from app.aruba_154_generation import _environment, _run_offline


class DownstreamDashboardLockTests(unittest.TestCase):
    def make_release(self, root):
        release = root / "release"
        release.mkdir()
        (release / "freeze_manifest.json").write_text(json.dumps({"payload": {"protocol": {
            "models": ["us.openai.gpt-6.2-sol"]}}}))
        return release

    def test_lock_conflict_is_explained_without_a_traceback(self):
        result = subprocess.CompletedProcess([], 1, "", "Traceback ...\nRuntimeError: 同じreleaseの操作がすでに進行中です。\n")
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            with patch("app.aruba_154_generation.subprocess.run", return_value=result):
                with self.assertRaisesRegex(RuntimeError, "同じreleaseの処理が実行中です") as caught:
                    _run_offline(["fake"], root, self.make_release(root))
            self.assertNotIn("Traceback", str(caught.exception))

    def test_other_failure_details_remain_available(self):
        result = subprocess.CompletedProcess([], 1, "", "input checksum mismatch")
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            with patch("app.aruba_154_generation.subprocess.run", return_value=result):
                with self.assertRaisesRegex(RuntimeError, "input checksum mismatch"):
                    _run_offline(["fake"], root, self.make_release(root))

    def test_child_environment_uses_frozen_opus_model_and_keeps_api_disabled_by_default(self):
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            release = self.make_release(root)
            record = {"payload": {"protocol": {"models": ["us.anthropic.claude-opus-5-5"]}}}
            (release / "freeze_manifest.json").write_text(json.dumps(record))
            env = _environment(root, release)
            self.assertEqual(env["BEDROCK_MODEL_ID"], "us.anthropic.claude-opus-5-5")
            self.assertEqual(env["BPM_ALLOW_EXTERNAL_API"], "0")
            self.assertEqual(env["BPM_GENERATION_RELEASE"], str(release / "freeze_manifest.json"))


if __name__ == "__main__":
    unittest.main()
