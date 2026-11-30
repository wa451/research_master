"""The formal SwitchBot panel must bind to the selected snapshot."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from app import switchbot_generation


class SwitchBotSnapshotPanelTests(unittest.TestCase):
    def test_mismatched_snapshot_stops_before_generation_controls(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            release = root / 'artifacts/downstream_gpt62_sol/release'
            (release / 'source/scripts').mkdir(parents=True)
            (release / 'freeze_manifest.json').write_text(json.dumps({'payload': {'protocol': {
                'protocol_id': 'downstream_gpt62_sol_v1'}}}))
            (release / 'source/scripts/run_switchbot_generation.py').touch()
            (release / 'source/scripts/evaluate_10_formal_generation.py').touch()
            inputs = root / 'inputs'
            inputs.mkdir()
            (inputs / 'preparation.json').write_text(json.dumps({
                'snapshot': {'directory': str(root / 'old-snapshot')},
                'split': {'train_start': 'a', 'train_end_exclusive': 'b'},
            }))
            ui = MagicMock()
            ui.button.return_value = False
            ui.selectbox.return_value = release
            with patch.object(switchbot_generation, 'st', ui), \
                 patch.object(switchbot_generation, 'sha256', return_value='same'), \
                 patch.object(switchbot_generation, 'render_plan_status') as plans:
                switchbot_generation.render(root, {'model_id': 'us.openai.gpt-6.2-sol',
                    'evaluation': '評価10', 'formal_selection': ('selection.json', 15, 0),
                    'output_dir': str(inputs), 'snapshot': str(root / 'new-snapshot')})
            ui.error.assert_called_once()
            self.assertIn('一致しません', ui.error.call_args.args[0])
            plans.assert_not_called()

    def test_verified_panel_uses_selected_inputs_and_isolated_results(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            release = root / 'artifacts/downstream_gpt62_sol/release'
            (release / 'source/scripts').mkdir(parents=True)
            (release / 'freeze_manifest.json').write_text(json.dumps({'payload': {'protocol': {
                'protocol_id': 'downstream_gpt62_sol_v1'}}}))
            (release / 'source/scripts/run_switchbot_generation.py').touch()
            (release / 'source/scripts/evaluate_10_formal_generation.py').touch()
            inputs, snapshot = root / 'new-inputs', root / 'new-snapshot'
            inputs.mkdir()
            (inputs / 'preparation.json').write_text(json.dumps({
                'snapshot': {'directory': str(snapshot)},
                'split': {'train_start': 'a', 'train_end_exclusive': 'b'},
            }))
            ui = MagicMock()
            ui.button.side_effect = lambda label, **kw: label == 'SwitchBot入力を再構築して検証'
            ui.selectbox.return_value = release
            ui.form_submit_button.return_value = False
            with patch.object(switchbot_generation, 'st', ui), \
                 patch.object(switchbot_generation, 'sha256', return_value='same'), \
                 patch.object(switchbot_generation, 'render_plan_status', return_value=None), \
                 patch.object(switchbot_generation, '_running', return_value=False), \
                 patch.object(switchbot_generation, '_launch') as launch:
                switchbot_generation.render(root, {'model_id': 'us.openai.gpt-6.2-sol',
                    'evaluation': '評価10', 'formal_selection': ('selection.json', 15, 0),
                    'output_dir': str(inputs), 'snapshot': str(snapshot), 'dry_run': True, 'results_dir': 'results', 'method': 'llm'})
            command = launch.call_args.args[0]
            self.assertEqual(command[command.index('--inputs') + 1], str(inputs.resolve()))
            result = Path(command[command.index('--results') + 1])
            self.assertIn('downstream_gpt62_sol_v1', result.parts)
            self.assertNotIn('switchbot_15_0', result.parts)
            self.assertEqual(command[-2:], ['--stage', 'verify-input'])

    def test_missing_preparation_does_not_enable_generation(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            release = root / 'artifacts/downstream_gpt62_sol/release'
            (release / 'source/scripts').mkdir(parents=True)
            (release / 'freeze_manifest.json').write_text(json.dumps({'payload': {'protocol': {
                'protocol_id': 'downstream_gpt62_sol_v1'}}}))
            (release / 'source/scripts/run_switchbot_generation.py').touch()
            (release / 'source/scripts/evaluate_10_formal_generation.py').touch()
            ui = MagicMock()
            ui.button.return_value = False
            ui.selectbox.return_value = release
            with patch.object(switchbot_generation, 'st', ui), \
                 patch.object(switchbot_generation, 'sha256', return_value='same'), \
                 patch.object(switchbot_generation, 'render_plan_status') as plans:
                switchbot_generation.render(root, {'model_id': 'us.openai.gpt-6.2-sol',
                    'evaluation': '評価10', 'formal_selection': ('selection.json', 15, 0),
                    'output_dir': 'missing', 'snapshot': 'new-snapshot'})
            ui.warning.assert_called_once()
            plans.assert_not_called()


if __name__ == '__main__':
    unittest.main()
