import subprocess
from pathlib import Path
import unittest
from unittest.mock import patch

from app.aruba_154_generation import _run_offline


class DownstreamDashboardLockTests(unittest.TestCase):
    def test_lock_conflict_is_explained_without_a_traceback(self):
        result = subprocess.CompletedProcess([], 1, "", "Traceback ...\nRuntimeError: 同じreleaseの操作がすでに進行中です。\n")
        with patch("app.aruba_154_generation.subprocess.run", return_value=result):
            with self.assertRaisesRegex(RuntimeError, "同じreleaseの処理が実行中です") as caught:
                _run_offline(["fake"], Path("/tmp/repo"), Path("/tmp/release"))
        self.assertNotIn("Traceback", str(caught.exception))

    def test_other_failure_details_remain_available(self):
        result = subprocess.CompletedProcess([], 1, "", "input checksum mismatch")
        with patch("app.aruba_154_generation.subprocess.run", return_value=result):
            with self.assertRaisesRegex(RuntimeError, "input checksum mismatch"):
                _run_offline(["fake"], Path("/tmp/repo"), Path("/tmp/release"))


if __name__ == "__main__":
    unittest.main()
