from datetime import datetime, timedelta
from pathlib import Path
import tempfile
import unittest
from scripts.prepare_aruba_offline import fixed_table_series
from src.behavior_pattern_mining.evaluation.adl import build_network_equivalent_state_series_from_labeled_casas


class ArubaOfflinePreparationTests(unittest.TestCase):
    def test_mapped_state_boundaries_are_coalesced_without_crossing_gaps(self):
        from src.behavior_pattern_mining.evaluation.aruba_formal_inputs import coalesce_adjacent_states
        start = datetime(2020, 1, 1)
        t = lambda seconds: start + timedelta(seconds=seconds)
        intervals = [(t(0), t(2), "その他"), (t(2), t(5), "その他"),
                     (t(5), t(6), "状態1"), (t(7), t(8), "状態1")]
        self.assertEqual(coalesce_adjacent_states(intervals), [
            (t(0), t(5), "その他"), (t(5), t(6), "状態1"), (t(7), t(8), "状態1")
        ])

    def test_shared_sensor_cache_matches_the_normal_native_builder(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);source=root/'source.txt';table=root/'states.txt';mapping=root/'map.json'
            source.write_text('2020-01-01 00:00:00 M1 OFF\n2020-01-01 05:59:00 M1 ON\n2020-01-01 06:01:00 M1 OFF\n2020-01-02 07:00:00 M1 ON\n')
            table.write_text('状態\tmotion\n状態1\t0\n状態2\t1\n');mapping.write_text('{"M1":"motion"}')
            cache={}
            for h in (0,1):
                prepared=fixed_table_series(source,table,mapping,h,5,cache)
                direct=build_network_equivalent_state_series_from_labeled_casas(source,table,h,5,mapping)
                self.assertEqual(prepared,direct)
            self.assertEqual(len(cache),1)
