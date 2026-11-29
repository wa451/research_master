"""Verify that dashboard condition defaults use the selected formal manifest."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from app.evaluation7_selection import verified_selection
from app.streamlit_app import selected_aruba_condition


class FormalSelectionTests(unittest.TestCase):
    def test_new_model_uses_verified_manifest_and_old_model_retains_legacy_defaults(self):
        manifest = Path("/tmp/selection.json")
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            with patch("app.streamlit_app.PROJECT_ROOT", root), patch(
                "app.streamlit_app.cached_formal_selection", return_value=(manifest, 15, 0)
            ), patch("app.streamlit_app.st.caption"), patch("app.streamlit_app.st.warning"):
                from app.evaluation7_selection import MANIFEST_PATH
                path = root / MANIFEST_PATH
                path.parent.mkdir(parents=True)
                path.touch()
                (path.parent / "evaluation7_completion.json").touch()
                self.assertEqual(selected_aruba_condition({"model_id": "us.openai.gpt-6.2-sol"}), (manifest, 15, 0))
                self.assertEqual(selected_aruba_condition({"model_id": "us.anthropic.claude-opus-5-5"}), (manifest, 15, 0))
                self.assertEqual(selected_aruba_condition({"model_id": "us.openai.gpt-5.6-sol"}), (None, 10, 2))

    def test_invalid_formal_completion_is_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            from app.evaluation7_selection import MANIFEST_PATH
            (root / MANIFEST_PATH).parent.mkdir(parents=True)
            with patch("app.evaluation7_selection.subprocess.run") as run:
                run.return_value.returncode = 1
                run.return_value.stderr = "ValueError: changed completion"
                with self.assertRaisesRegex(ValueError, "changed completion"):
                    verified_selection(root)


if __name__ == "__main__":
    unittest.main()
