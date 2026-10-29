from datetime import datetime, timedelta
from pathlib import Path
import tempfile
import unittest
from dataclasses import replace
from unittest.mock import patch

from scripts.audit_support.reviewer_scoring import indexes, select_matches, score_prefiltered, metric_fields
from scripts.audit_c1_h7_h3 import guard, aggregate_runs
from src.behavior_pattern_mining.evaluation.adl import StateInterval
from src.behavior_pattern_mining.evaluation.adl_interpretation_set import InterpretationPattern


class ReviewerAuditTests(unittest.TestCase):
    def test_h7_counterfactual_exposes_carry_in_and_rejects_gap(self):
        start=datetime(2020,1,1,5,59)
        spans=[StateInterval(start,start+timedelta(minutes=2),'A'),
               StateInterval(start+timedelta(minutes=2),start+timedelta(minutes=3),'B')]
        pattern=InterpretationPattern('P','routine',('A','B'),('Meal',),time_band='Morning')
        before=indexes(spans,{pattern.sequence},False)
        after=indexes(spans,{pattern.sequence},True)
        self.assertEqual(select_matches(pattern,before,False),[])
        self.assertEqual(len(select_matches(pattern,after,True)),1)
        spans[1]=StateInterval(start+timedelta(minutes=3),start+timedelta(minutes=4),'B')
        self.assertEqual(indexes(spans,{pattern.sequence},True).get(pattern.sequence,[]),[])

    def test_prefiltered_scoring_does_not_fallback_to_another_time_band_id(self):
        from src.behavior_pattern_mining.evaluation.adl import ADLInterval
        from src.behavior_pattern_mining.evaluation.adl_interpretation_set import PatternOccurrenceInterval
        start=datetime(2020,1,1,7)
        pattern=InterpretationPattern('P_Morning','routine',('A','B'),('Meal',),time_band='Morning')
        other=replace(pattern,pattern_id='P_Night',time_band='Night')
        occurrence=PatternOccurrenceInterval(pattern.pattern_id,'routine',pattern.sequence,start,start+timedelta(minutes=1))
        truth=[ADLInterval(start,start+timedelta(minutes=1),'Meal_Preparation','Meal')]
        rows,summary=score_prefiltered([pattern,other],[occurrence],truth,'legacy10')
        self.assertEqual(metric_fields(summary)['na_patterns'],0)
        _,undefined=score_prefiltered([pattern],[occurrence],[],'legacy10')
        self.assertEqual(metric_fields(undefined)['na_patterns'],1)
        self.assertEqual([row['num_occurrences'] for row in rows],[1,0])
        self.assertEqual(rows[1]['occurrence_status'],'no_occurrence')

    def test_offline_guard_rejects_network_process_and_protected_write(self):
        with tempfile.TemporaryDirectory() as directory,patch('sys.addaudithook') as install:
            output=Path(directory).resolve()
            counts=guard(output)
            hook=install.call_args.args[0]
            for event,args in [('socket.connect',()),('subprocess.Popen',()),
                               ('open',(str(output.parent/'protected.json'),'w',0))]:
                with self.assertRaises(RuntimeError):hook(event,args)
            self.assertEqual(counts,{'api_calls':0,'network_attempts':1,'process_attempts':1,'denied_writes':1})

    def test_run_mean_uses_runs_not_pooled_pattern_counts(self):
        rows=[dict(evaluation='6 Full',model='m',method='p',condition='c',variant='v',
                   precision=f,recall=f,f1=f,jaccard=f,exact_set_match=f,patterns=n,
                   occurrences=n,na_patterns=0,non_evaluable_patterns=0)
              for f,n in ((0,100),(1,1))]
        self.assertEqual(aggregate_runs(rows)[0]['f1_mean'],0.5)
