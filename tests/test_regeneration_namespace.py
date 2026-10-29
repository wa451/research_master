import json
from pathlib import Path
import runpy
import sys
import tempfile
import unittest
from unittest.mock import patch

from src.behavior_pattern_mining.evaluation.evaluation6_manifest import (
    complete_holdout_condition, formal_artifact_paths, load_evaluation7_best_condition_manifest,
)
from src.behavior_pattern_mining.evaluation.strict_ablation import strict_ablation_paths


class RegenerationNamespaceTests(unittest.TestCase):
    def test_selected_namespace_keeps_full_strict_and_state_outputs_off_legacy_paths(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);manifest=root/'best.json'
            manifest.write_text(json.dumps(dict(K=10,h=2,generation_days=14,artifact_namespace='regeneration_20261030')))
            condition=complete_holdout_condition(load_evaluation7_best_condition_manifest(manifest),default_generation_days=14)
            paths=formal_artifact_paths(project_root=root,results_root=root/'results/model',output_root=root/'output/model',dataset='aruba',condition=condition,llm_only_time_mode='split')
            for field in ['patterns_proposed','patterns_direct','output_dir']:
                self.assertTrue(paths[field].is_relative_to(root/'results/model/regeneration_20261030'))
            self.assertTrue(paths['state_series'].is_relative_to(root/'output/model/regeneration_20261030'))
            strict=strict_ablation_paths(project_root=root,results_root=root/'results/model',output_root=root/'output/model',dataset='aruba',condition=condition)
            self.assertTrue(strict.root.is_relative_to(root/'results/model/regeneration_20261030'))
            self.assertEqual(strict.state_series,paths['state_series'])
            for invalid in ['../old','/absolute','..','a/b']:
                manifest.write_text(json.dumps(dict(K=10,h=2,artifact_namespace=invalid)))
                with self.assertRaisesRegex(ValueError,'namespace'):
                    load_evaluation7_best_condition_manifest(manifest)

    def test_proposed_cli_forwards_audited_input_and_expected_model_without_calling_api(self):
        with patch('src.behavior_pattern_mining.llm.pattern_extractor.main') as main, patch.object(sys,'argv',[
            'run_llm_extraction.py','--input-modes-dir','corrected-STN','--output-dir','new-patterns',
            '--expected-model-id','us.openai.gpt-5.6-sol','--run-ids','1','2','3','4','5']):
            runpy.run_path(str(Path(__file__).resolve().parents[1]/'scripts/run_llm_extraction.py'),run_name='__main__')
        self.assertEqual(main.call_args.kwargs['input_modes_dir'],Path('corrected-STN'))
        self.assertEqual(main.call_args.kwargs['expected_model_id'],'us.openai.gpt-5.6-sol')
        self.assertEqual(main.call_args.kwargs['run_ids'],[1,2,3,4,5])
