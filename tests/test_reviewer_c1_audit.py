from datetime import datetime, timedelta
import unittest

from scripts.audit_support.reviewer_c1 import production_payload


class C1ProductionAuditTests(unittest.TestCase):
    def test_c1_audit_uses_production_payload_with_fixed_sensor_table(self):
        start=datetime(2020,1,1,5,59)
        graph, stats=production_payload(['Sensor'],{(0,):'状態1',(1,):'状態2'},
            [(start,start+timedelta(minutes=2),'状態1'),
             (start+timedelta(minutes=2),start+timedelta(minutes=3),'状態2')],'Morning')
        self.assertEqual(graph['nodes'],[
            {'state_id':'状態1','active_sensors':[],'avg_duration_minutes_per_day':1.0},
            {'state_id':'状態2','active_sensors':['Sensor'],'avg_duration_minutes_per_day':1.0}])
        self.assertEqual(graph['edges'],[{'from':'状態1','to':'状態2','probability':1.0}])
        self.assertEqual(sum(stats.durations.values()),120)
