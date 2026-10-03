from __future__ import annotations

import csv
from dataclasses import replace
import io
import json
import math
from pathlib import Path
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr

from src.behavior_pattern_mining.evaluation.result_summary.core import (
    Diagnostics, ResultRecord, aggregate, deduplicate, model_usage,
)
from src.behavior_pattern_mining.evaluation.result_summary.readers import Reader
from src.behavior_pattern_mining.evaluation.result_summary.exports import (
    csv_export, latex_escape, latex_export, markdown_export,
)
from src.behavior_pattern_mining.evaluation.result_summary.cli import main


class SummaryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / 'results'
        self.root.mkdir()
        self.d = Diagnostics()

    def write_json(self, path, payload):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload), encoding='utf-8')

    def write_csv(self, path, rows):
        path.parent.mkdir(parents=True, exist_ok=True)
        csv_export(path, rows)

    def fixture(self, runs=(1, 2), expected=2, model='gpt-fixture', evaluation=7):
        folder = self.root / model / 'study'
        self.write_json(folder.parent / 'model_metadata.json',
                        {'model_id': 'test.model', 'result_name': model, 'provider': 'bedrock'})
        meta = {'dataset': 'aruba_individual', 'runs_requested': expected, 'run_ids_requested': list(range(1, expected + 1)),
                'days': 14, 'n_states': 10, 'hamming_threshold': 2,
                'split_mode': 'holdout', 'evaluation_role': 'validation',
                'condition_pairs': [{'n_states': 10, 'hamming_threshold': 2}]}
        meta_name = 'evaluation7_summary.json' if evaluation == 7 else 'evaluation6_comparison_summary.json'
        csv_name = 'evaluation7_condition_summary_by_run.csv' if evaluation == 7 else 'evaluation6_method_comparison_by_run.csv'
        self.write_json(folder / meta_name, meta)
        rows = []
        for run in runs:
            rows.append({'method': 'proposed', 'run': run, 'condition_id': '10_2_14days',
                         'mean_multilabel_precision': 0.9, 'mean_multilabel_recall': 0.4,
                         'mean_multilabel_f1': 0.2 * run, 'mean_jaccard': 0.1 * run})
        self.write_csv(folder / csv_name, rows)
        return folder

    def records(self):
        return Reader(self.root, self.d).discover()

    def test_parser_preserves_saved_metric_and_metadata(self):
        self.fixture()
        records = self.records()
        self.assertEqual(len(records), 2)
        r = records[0]
        self.assertEqual((r.evaluation, r.dataset, r.K, r.h, r.input_days), (7, 'aruba', 10, 2, 14))
        self.assertEqual(r.f1, .2)
        self.assertEqual(r.model_id, 'test.model')
        self.assertIsNone(r.seed)
        self.assertEqual(r.source_row, 2)
        self.assertEqual(r.parameters['sensor_representation'], 'individual')

    def test_mean_sample_std_and_extrema_do_not_recompute_f1(self):
        self.fixture()
        row = aggregate(self.records(), self.d)[0]
        self.assertAlmostEqual(row['f1_mean'], .3)
        self.assertAlmostEqual(row['f1_std'], math.sqrt(.02))
        self.assertEqual((row['f1_n'], row['f1_min'], row['f1_max']), (2, .2, .4))
        self.assertNotAlmostEqual(row['f1_mean'], 2 * .9 * .4 / (.9 + .4))

    def test_single_run_and_single_seed_std_match_producers(self):
        r = ResultRecord(evaluation=7, run=1, f1=.3)
        self.assertEqual(aggregate([r], self.d)[0]['f1_std'], 0)
        self.assertIsNone(aggregate([replace(r, evaluation=9, grain='seed_run', seed=11)], self.d)[0]['f1_std'])

    def test_hierarchical_seed_mean_and_incomplete_seed(self):
        rs = [ResultRecord(evaluation=9, grain='seed_run', run=run, seed=seed, f1=value,
                           expected_runs=[1, 2])
              for seed, run, value in [(11, 1, .2), (11, 2, .4), (22, 1, .6), (22, 2, .8), (33, 1, 1.)]]
        result = aggregate(rs, self.d)[0]
        self.assertEqual(result['n'], 2)
        self.assertAlmostEqual(result['f1_mean'], .5)
        self.assertAlmostEqual(result['f1_std'], math.sqrt(.08))
        self.assertTrue(any(x['code'] == 'missing_runs' for x in self.d.items))

    def test_metric_missing_in_one_repeat_excludes_seed_for_that_metric(self):
        rs = [ResultRecord(evaluation=9, grain='seed_run', run=i, seed=11,
                           f1=.5 if i == 1 else None, precision=.2) for i in (1, 2)]
        result = aggregate(rs, self.d)[0]
        self.assertEqual(result['f1_n'], 0)
        self.assertEqual(result['precision_n'], 1)
        self.assertIsNone(result['f1_mean'])

    def test_expected_run_identity_not_just_count(self):
        self.fixture(runs=(1, 3), expected=2)
        aggregate(self.records(), self.d)
        message = next(x['message'] for x in self.d.items if x['code'] == 'missing_runs')
        self.assertIn('missing=[2]', message)
        self.assertIn('unexpected=[3]', message)

    def test_duplicate_and_conflicting_records(self):
        r = ResultRecord(run=1, f1=.5)
        self.assertEqual(len(deduplicate([r, replace(r, source_row=3)], self.d)), 1)
        self.assertEqual(deduplicate([r, replace(r, f1=.6)], self.d), [])
        self.assertEqual([d['code'] for d in self.d.items], ['duplicate', 'duplicate_conflict'])

    def test_scope_and_study_are_never_pooled(self):
        r = ResultRecord(evaluation=6, run=1, f1=.5)
        rs = [r, replace(r, metric_scope='conditional'), replace(r, experiment='other')]
        self.assertEqual(len(aggregate(rs, self.d)), 3)

    def test_invalid_values_become_null_with_warnings(self):
        folder = self.fixture(runs=(1,))
        p = folder / 'evaluation7_condition_summary_by_run.csv'
        with p.open() as f:
            rows = list(csv.DictReader(f))
        rows[0].update(mean_multilabel_precision='NaN', mean_multilabel_recall='1.2', mean_multilabel_f1='-0.1', mean_jaccard='oops')
        self.write_csv(p, rows)
        r = self.records()[0]
        self.assertTrue(all(getattr(r, m) is None for m in ('precision', 'recall', 'f1', 'jaccard')))
        self.assertEqual(sum(d['code'] == 'invalid_value' for d in self.d.items), 4)

    def test_json_parse_error_and_missing_file_are_visible(self):
        folder = self.fixture()
        (folder / 'evaluation7_summary.json').write_text('{bad')
        self.records()
        self.assertIn('json_parse_error', [d['code'] for d in self.d.items])
        (folder / 'evaluation7_condition_summary_by_run.csv').unlink()
        self.records()
        self.assertIn('missing_file', [d['code'] for d in self.d.items])

    def test_missing_condition(self):
        folder = self.fixture()
        p = folder / 'evaluation7_summary.json'
        data = json.loads(p.read_text())
        data['condition_pairs'].append({'n_states': 20, 'hamming_threshold': 2})
        self.write_json(p, data)
        self.records()
        self.assertIn('missing_condition', [d['code'] for d in self.d.items])

    def test_pooled_time_bands_have_no_run_statistics(self):
        folder = self.fixture(evaluation=6)
        self.write_csv(folder / 'evaluation6_by_time_band_by_method.csv',
                       [{'method': 'proposed', 'time_band': 'Morning', 'mean_multilabel_f1': .75,
                         'mean_multilabel_precision': .8, 'mean_multilabel_recall': .7, 'mean_jaccard': .6}])
        records = self.records()
        pooled = [r for r in records if r.grain == 'pooled_patterns']
        self.assertEqual(pooled[0].f1, .75)
        self.assertEqual(len(aggregate(records, self.d)), 1)

    def test_hestia_json_uses_primary_metrics_and_baseline_has_no_model(self):
        folder = self.root / 'gpt-fixture' / '9_hestia' / 'test'
        self.write_json(folder / 'evaluation9_summary.json', {
            'runs': [{'condition': 'house', 'method': 'frequency', 'seed': 11, 'run_id': 1, 'status': 'complete',
                      'metrics': {'precision': .2, 'recall': .3, 'f1': .24, 'adl': {'macro_f1': .8}}}],
            'summary': [{'condition': 'house', 'method': 'frequency', 'expected_runs': 1, 'expected_seeds': 1}]})
        r = self.records()[0]
        self.assertEqual((r.f1, r.adl_macro_f1, r.seed, r.run), (.24, .8, 11, 1))
        self.assertIsNone(r.jaccard)
        self.assertIsNone(r.model_id)
        self.assertEqual(r.expected_runs, [1])

    def usage_fixture(self, mismatch=False):
        folder = self.root / 'gpt-fixture' / 'aruba_individual_10_2_14days'
        self.write_json(folder / 'model_metadata.json', {'model_id': 'test.model', 'result_name': 'gpt-fixture', 'provider': 'bedrock'})
        self.write_csv(folder / 'llm_modes_metrics_10_2_14days_run1.csv', [
            {'run': 1, 'mode_file': f'state_transition_{band}.json', 'model': 'test.model',
             'prompt_tokens': 10, 'response_tokens': 20, 'total_tokens': 100 if mismatch else 30, 'duration_sec': 2}
            for band in ('Morning', 'Daytime', 'Night', 'Midnight')])
        pricing = Path(self.tmp.name) / 'pricing.json'
        self.write_json(pricing, {'bedrock': {'test.model': {'input_usd_per_1m_tokens': 1, 'output_usd_per_1m_tokens': 2}}})
        return Reader(self.root, self.d, pricing).discover()

    def test_usage_and_existing_pricing_helper(self):
        r = self.usage_fixture()[0]
        self.assertEqual((r.input_tokens, r.output_tokens, r.total_tokens, r.request_count), (40, 80, 120, 4))
        self.assertAlmostEqual(r.estimated_cost_usd, .0002)
        self.assertIsNone(r.actual_cost_usd)
        self.assertEqual(r.execution_time_scope, 'api_response_seconds')
        self.assertIsNone(r.timestamp)

    def test_inconsistent_tokens_prevent_cost_estimation(self):
        r = self.usage_fixture(mismatch=True)[0]
        self.assertIsNone(r.estimated_cost_usd)
        self.assertEqual(r.total_tokens, 400)
        self.assertIn('token_accounting', [d['code'] for d in self.d.items])

    def test_model_usage_does_not_bill_metric_copies(self):
        r = ResultRecord(record_type='usage', input_tokens=10)
        usage = model_usage([r, replace(r, record_type='metric')])[0]
        self.assertEqual(usage['input_tokens_known_sum'], 10)
        self.assertEqual(usage['actual_cost_usd_n_missing'], 1)

    def test_snapshot_excluded(self):
        folder = self.root / 'final_evaluation_snapshot'
        self.write_json(folder / 'evaluation9_summary.json', {'runs': []})
        reader = Reader(self.root, self.d)
        self.assertEqual(reader.discover(), [])
        self.assertEqual(reader.inventory['excluded'], {'final_evaluation_snapshot': 1})

    def test_csv_export_preserves_zero_null_precision_and_json(self):
        path = Path(self.tmp.name) / 'test.csv'
        csv_export(path, [{'f1': 0, 'recall': None, 'precision': .123456789, 'parameters': {'h': 0}}])
        with path.open() as f:
            row = next(csv.DictReader(f))
        self.assertEqual(row['f1'], '0')
        self.assertEqual(row['recall'], '')
        self.assertEqual(float(row['precision']), .123456789)
        self.assertEqual(json.loads(row['parameters']), {'h': 0})

    def test_markdown_latex_and_escaping(self):
        records = [ResultRecord(evaluation=7, method='a_b&c%', model='x|y', run=i, f1=.2 * i) for i in (1, 2)]
        rows = aggregate(records, self.d)
        md, tex = markdown_export(rows), latex_export(rows)
        self.assertIn('0.3000 ± 0.1414 (2)', md)
        self.assertIn(r'x\|y', md)
        self.assertIn(r'0.3000 $\pm$ 0.1414 (2)', tex)
        self.assertIn(r'a\_b\&c\%', tex)
        self.assertEqual(latex_escape('#${}'), r'\#\$\{\}')
        self.assertEqual(tex.count(r'\begin{table}'), tex.count(r'\end{table}'))

    def test_cli_filters_and_read_only_deterministic_exports(self):
        self.fixture(model='gpt-one')
        self.fixture(model='gpt-two')
        before = {str(p): p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        outputs = []
        for i in range(2):
            out = Path(self.tmp.name) / f'out{i}'
            outputs.append(out)
            with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                self.assertEqual(main(['--results', str(self.root), '--output', str(out), '--experiment', '7',
                                       '--model', 'gpt-one', '--method', 'proposed', '--dataset', 'aruba', '--run', '1']), 0)
            data = json.loads((out / 'results.json').read_text())
            self.assertEqual(len(data['raw_results']), 1)
            self.assertEqual(data['raw_results'][0]['model'], 'gpt-one')
            self.assertFalse(any(x['code'] == 'missing_runs' for x in data['warnings']))
            self.assertTrue((out / 'tables/evaluation7.tex').is_file())
            self.assertTrue((out / 'tables/evaluation7.md').is_file())
        self.assertEqual((outputs[0] / 'raw_results.csv').read_bytes(), (outputs[1] / 'raw_results.csv').read_bytes())
        self.assertEqual(before, {str(p): p.read_bytes() for p in self.root.rglob('*') if p.is_file()})

    def test_cli_protects_input_and_existing_output(self):
        for out in (self.root / 'summary', self.root):
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as cm:
                main(['--results', str(self.root), '--output', str(out)])
            self.assertEqual(cm.exception.code, 2)

    def test_strict_empty_selection_still_writes_audit(self):
        self.fixture()
        out = Path(self.tmp.name) / 'strict'
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            code = main(['--results', str(self.root), '--output', str(out), '--model', 'absent', '--format', 'csv', '--strict'])
        self.assertEqual(code, 2)
        self.assertTrue((out / 'audit.json').is_file())
        self.assertFalse((out / 'results.json').exists())

    def test_eval5_static_baseline_is_one_observation(self):
        folder = self.root / 'model' / '5_quality'
        self.write_json(folder / 'evaluation5_summary.json', {
            'runs_requested': 5, 'runs_completed': [1, 2, 3, 4, 5],
            'baseline_run_policy': {'static_baseline_methods': ['frequency']}})
        self.write_csv(folder / 'evaluation5_summary_by_method_by_run.csv', [
            {'method': 'frequency', 'run': 1, 'useful_non_redundant_pattern_rate': .3,
             'fragmentation_rate': .2, 'contextless_useless_rate': .1}])
        record = self.records()[0]
        row = aggregate([record], self.d)[0]
        self.assertEqual(row['useful_non_redundant_pattern_rate_n'], 1)
        self.assertEqual(row['useful_non_redundant_pattern_rate_mean'], .3)
        self.assertIsNone(row['precision_mean'])
        self.assertNotIn('missing_runs', [d['code'] for d in self.d.items])
        self.assertIn('Useful', markdown_export([row]))

    def test_eval10_preserves_recurrence_meaning_and_missing_status(self):
        folder = self.root / 'model' / '10_switchbot'
        self.write_json(folder / 'evaluation10_summary.json', {
            'preparation': {'parameters': {'n_states': 10, 'hamming_threshold': 2},
                            'split': {'train_days': 21, 'test_days': 10}},
            'summary': [{'method': 'llm', 'requested_runs': 2}]})
        self.write_csv(folder / 'evaluation10_summary_by_run.csv', [
            {'method': 'llm', 'run': 1, 'status': 'complete', 'test_supported_pattern_fraction': .5,
             'mean_test_day_recurrence': .2, 'test_transition_coverage': .3},
            {'method': 'llm', 'run': 2, 'status': 'missing', 'test_supported_pattern_fraction': '',
             'mean_test_day_recurrence': '', 'test_transition_coverage': ''}])
        records = self.records()
        self.assertEqual((records[0].dataset, records[0].input_days, records[0].matching_days), ('switchbot', 21, 10))
        summary = aggregate(records, self.d)[0]
        self.assertEqual(summary['test_supported_pattern_fraction_mean'], .5)
        self.assertEqual(summary['test_supported_pattern_fraction_n'], 1)
        self.assertIsNone(summary['precision_mean'])
        self.assertIn('FRR', markdown_export([summary]))
        self.assertNotIn('Precision', markdown_export([summary]))

    def test_duplicate_usage_call_not_double_billed(self):
        self.usage_fixture()
        path = next(self.root.rglob('llm_modes_metrics*.csv'))
        with path.open() as f:
            rows = list(csv.DictReader(f))
        self.write_csv(path, rows + rows[:1])
        record = self.records()[0]
        self.assertEqual(record.request_count, 4)
        self.assertEqual(record.input_tokens, 40)
        self.assertIn('duplicate_usage', [d['code'] for d in self.d.items])

    def test_missing_usage_does_not_split_quality_population(self):
        records = [ResultRecord(evaluation=6, run=1, f1=.2, execution_time=10,
                                execution_time_scope='api_response_seconds'),
                   ResultRecord(evaluation=6, run=2, f1=.4)]
        summary = aggregate(records, self.d)
        self.assertEqual(len(summary), 1)
        self.assertEqual(summary[0]['f1_n'], 2)
        self.assertEqual(summary[0]['execution_time_n'], 1)

    def test_invalid_schema_warns_instead_of_crashing(self):
        self.write_json(self.root / 'evaluation9_summary.json', {'runs': [{}], 'summary': [None]})
        self.records()
        self.assertTrue(self.d.items)

    def test_missing_seed_count(self):
        r = ResultRecord(evaluation=9, grain='seed_run', seed=11, run=1,
                         f1=.3, expected_seeds=3, expected_runs=[1])
        aggregate([r], self.d)
        self.assertIn('Expected 3 seeds, found 1', self.d.items[0]['message'])

    def test_eval8_evaluated_status_and_empty_band_population(self):
        folder = self.root / '8_frequency' / 'fixed'
        self.write_json(folder / 'evaluation8_summary.json', {
            'frequency_band_mode': 'fixed_ranges_by_num_occurrences', 'runs_evaluated': [1, 2, 3]})
        self.write_csv(folder / 'evaluation8_by_frequency_band_by_run.csv', [
            {'method': 'proposed', 'run': run, 'frequency_band': '1-9',
             'evaluation_status': 'evaluated' if run < 3 else 'empty_band',
             'mean_multilabel_precision': .5 if run < 3 else '',
             'mean_multilabel_recall': .5 if run < 3 else '',
             'mean_multilabel_f1': .2 * run if run < 3 else '',
             'mean_jaccard': .1 * run if run < 3 else ''} for run in (1, 2, 3)])
        summary = aggregate(self.records(), self.d)[0]
        self.assertEqual((summary['n_records'], summary['f1_n']), (3, 2))
        self.assertAlmostEqual(summary['f1_mean'], .3)
        self.assertNotIn('missing_runs', [d['code'] for d in self.d.items])

    def test_expected_override_does_not_change_saved_sampling_contract(self):
        r = ResultRecord(evaluation=9, grain='seed_run', seed=11, run=1,
                         f1=.3, expected_runs=[1])
        row = aggregate([r], self.d, expected_runs=5)[0]
        self.assertEqual(row['f1_mean'], .3)
        self.assertIn('Expected 5 runs, found 1', self.d.items[0]['message'])


if __name__ == '__main__':
    unittest.main()
