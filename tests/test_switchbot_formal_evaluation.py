"""Formal SwitchBot evaluation only accepts verified complete runs."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import evaluate_10_formal_generation as bridge


class FormalEvaluationBridgeTests(unittest.TestCase):
    def test_complete_outputs_are_verified_and_missing_run_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            generated = root / 'formal' / 'patterns'
            generated.mkdir(parents=True)
            (generated / 'generation_status.json').write_text(json.dumps({
                'processing_complete': True, 'generation_complete': True, 'failures': []}))
            release = {'payload': {'protocol': {'protocol_id': 'formal', 'run_ids': [1, 2, 3, 4, 5]}}}
            prep = {'parameters': {'n_states': 15, 'hamming_threshold': 0}, 'split': {'train_days': 9}}
            for run in range(1, 6):
                (generated / f'llm_sequences_modes_15_0_9days_{run}.json').write_text('[]')
            with patch.object(bridge.subprocess, 'run') as dry, \
                 patch.object(bridge, 'verify', return_value=prep), \
                 patch.object(bridge, 'runtime_config', return_value='config'), \
                 patch.object(bridge, 'verify_proposed_outputs') as check:
                paths = bridge.validate(root / 'inputs', root / 'verification', generated, release)
                self.assertEqual(len(paths), 5)
                self.assertIn('dry-run', dry.call_args.args[0])
                check.assert_called_once()
                paths[2].unlink()
                with self.assertRaisesRegex(ValueError, 'five complete'):
                    bridge.validate(root / 'inputs', root / 'verification', generated, release)

    def test_failed_status_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve(); generated = root / 'formal'
            generated.mkdir()
            (generated / 'generation_status.json').write_text(json.dumps({
                'processing_complete': True, 'generation_complete': False, 'failures': ['bad']}))
            release = {'payload': {'protocol': {'protocol_id': 'formal', 'run_ids': [1, 2, 3, 4, 5]}}}
            with patch.object(bridge.subprocess, 'run'), patch.object(bridge, 'verify', return_value={}):
                with self.assertRaisesRegex(ValueError, 'incomplete'):
                    bridge.validate(root / 'inputs', root / 'verification', generated, release)


if __name__ == '__main__':
    unittest.main()
