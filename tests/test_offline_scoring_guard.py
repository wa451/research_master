"""Exercise the guard in a fresh interpreter because audit hooks are permanent."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class OfflineScoringGuardTests(unittest.TestCase):
    def test_network_subprocess_and_artifact_writes_are_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            result = root / "result"
            result.mkdir()
            artifact = root / "pattern.json"
            artifact.write_text("original", encoding="utf-8")
            code = '''
import os, pathlib, socket, subprocess, sys
from scripts.offline_scoring_guard import install
out, artifact = map(pathlib.Path, sys.argv[1:])
install(out)
assert os.environ["BPM_ALLOW_EXTERNAL_API"] == "0"
(out / "score.json").write_text("score")
checks = [lambda: artifact.write_text("changed"),
          lambda: socket.create_connection(("127.0.0.1", 1)),
          lambda: subprocess.run([sys.executable, "-c", "pass"]),
          lambda: os.rename(artifact, out / "stolen")]
for check in checks:
    try:
        check()
    except RuntimeError:
        pass
    else:
        raise AssertionError("guard did not reject an operation")
'''
            completed = subprocess.run([sys.executable, "-B", "-c", code, str(result), str(artifact)],
                                       cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True)
            self.assertEqual(completed.returncode, 0, completed.stderr)
            self.assertEqual(artifact.read_text(encoding="utf-8"), "original")
            self.assertEqual((result / "score.json").read_text(), "score")

    def test_resolved_symlink_cannot_redirect_writes(self):
        from scripts.offline_scoring_guard import audit_guard
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "out").mkdir()
            (root / "outside").mkdir()
            (root / "out" / "link").symlink_to(root / "outside", target_is_directory=True)
            guard = audit_guard(root / "out")
            with self.assertRaises(RuntimeError):
                guard("open", (str(root / "out" / "link" / "file"), "w", os.O_WRONLY))


if __name__ == "__main__":
    unittest.main()
