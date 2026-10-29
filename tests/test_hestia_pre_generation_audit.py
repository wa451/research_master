import csv
from pathlib import Path
import tempfile
import unittest

from scripts.audit_hestia_pre_generation import compare_fixed_input


class HestiaPreGenerationAuditTests(unittest.TestCase):
    def test_fixed_saved_state_table_retains_carry_in_without_extraction(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            table=root/'states.txt'
            table.write_text('状態\tSensor\n状態1\t0\n状態2\t1\n')
            events=root/'train.csv'
            with events.open('w',newline='') as stream:
                csv.writer(stream).writerows([
                    ['2025-01-06','00:00:00','Sensor','OFF'],
                    ['2025-01-06','05:59:00','Sensor','ON'],
                    ['2025-01-06','06:01:00','Sensor','OFF'],
                ])
            before=table.read_bytes()
            result=compare_fixed_input(events,table,dict(train_days=1,hamming_threshold=0,smoothing_window_sec=0))
            self.assertEqual(table.read_bytes(),before)
            morning=result['stable']['Morning']
            self.assertEqual(morning['count'],1)
            self.assertEqual(morning['dwell'],4*3600)
            self.assertEqual(morning['graph']['edges'],[{'from':'状態2','to':'状態1','probability':1.0}])
            self.assertEqual(result['stable'],result['visualizer'])
