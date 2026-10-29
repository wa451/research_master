from datetime import datetime, timedelta
import csv
import json
from pathlib import Path
import tempfile
import unittest

from src.behavior_pattern_mining.evaluation.adl import ADLInterval
from src.behavior_pattern_mining.evaluation.adl_interpretation_set import InterpretationPattern, PatternOccurrenceInterval
from src.behavior_pattern_mining.evaluation.wakeup_output import WakeupEvaluation


class WakeupCLIOutputTests(unittest.TestCase):
    def test_event_exports_use_observed_sensor_coverage_and_keep_run_identity(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);source=root/'sensor.txt'
            source.write_text('2020-01-01 12:00:00 M1 OFF\n2020-01-02 12:00:00 M1 ON\n')
            t=datetime(2020,1,2,7)
            labels=[ADLInterval(datetime(2020,1,1,23),t,'Sleeping','Sleep')]
            context=WakeupEvaluation(labels,source)
            pattern=InterpretationPattern('P','wake',('A','B'),('Wake-up',))
            occurrence=PatternOccurrenceInterval('P','wake',('A','B'),t,t+timedelta(minutes=1))
            args=dict(method='proposed',period_start=datetime(2020,1,1,12),period_end=datetime(2020,1,2,12),condition_id='10_2_14days')
            context.record([pattern],[occurrence],run=1,**args)
            context.record([pattern],[occurrence],run=2,**args)
            metadata=context.write(root/'scores')
            self.assertEqual(metadata['status'],'available')
            self.assertIsNone(metadata['new_event10_f1'])
            with (root/'scores/wakeup_event_scores.csv').open() as stream:
                rows=list(csv.DictReader(stream))
            self.assertEqual([r['run'] for r in rows],['1','2'])
            self.assertEqual([r['event_tp'] for r in rows],['1','1'])
            with (root/'scores/wakeup_events.csv').open() as stream:
                events=list(csv.DictReader(stream))
            self.assertEqual(len(events),1)
            self.assertEqual(events[0]['timestamp'],t.isoformat())
            self.assertEqual(len(context.periods),1)

    def test_annotation_csv_alone_never_invents_future_observation(self):
        with tempfile.TemporaryDirectory() as directory:
            context=WakeupEvaluation([])
            context.record([],[],method='proposed',run=1,period_start=datetime(2020,1,1),period_end=datetime(2020,1,2))
            metadata=context.write(directory)
            self.assertEqual(metadata['status'],'unavailable_no_sensor_observation_source')
            self.assertIsNone(context.scores[0].get('event_f1'))
            with (Path(directory)/'wakeup_events.csv').open() as stream:
                self.assertEqual(list(csv.DictReader(stream)),[])

    def test_selection_policy_prevents_legacy_ten_selection_from_silently_becoming_nine(self):
        from types import SimpleNamespace
        from src.behavior_pattern_mining.evaluation.adl_set_policy import validate_selection_policy
        args=SimpleNamespace(label_mode='nine',match_mode='exact',min_overlap_ratio_for_true_label=0.1)
        validate_selection_policy({},args)  # Old manifest compatibility is explicit.
        validate_selection_policy({'scoring_label_mode':'nine','match_mode':'exact'},args)
        with self.assertRaisesRegex(ValueError,'selection policy'):
            validate_selection_policy({'scoring_label_mode':'legacy10'},args)
        with self.assertRaisesRegex(ValueError,'selection policy'):
            validate_selection_policy({'scoring_label_mode':'nine','min_overlap_ratio_for_true_label':0.2},args)
