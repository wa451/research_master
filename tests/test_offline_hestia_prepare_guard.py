from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts.prepare_hestia_offline import ROOT, offline_guard


class OfflineHestiaPrepareGuardTests(unittest.TestCase):
    def test_guard_allows_only_fresh_paths_and_python_version_check(self):
        with tempfile.TemporaryDirectory() as directory, patch('sys.addaudithook') as install:
            output=Path(directory).resolve()
            counters=offline_guard([output])
            hook=install.call_args.args[0]
            hook('open',(str(output/'new.json'),'w',0))
            hook('subprocess.Popen',(str(ROOT/'.venv/bin/python'),[str(ROOT/'.venv/bin/python'),'--version'],None,None))
            with self.assertRaises(RuntimeError):hook('socket.connect',())
            with self.assertRaises(RuntimeError):hook('open',(str(output.parent/'old.json'),'w',0))
            with self.assertRaises(RuntimeError):hook('subprocess.Popen',('python',['python','extract.py'],None,None))
            self.assertEqual(counters,dict(api_calls=0,network_attempts=1,allowed_python_version_processes=1,denied_processes=1,denied_writes=1))
