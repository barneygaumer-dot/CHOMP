import tempfile, unittest, types, sys
from pathlib import Path
from unittest.mock import patch
try: import serial
except ImportError: sys.modules['serial']=types.ModuleType('serial')
import write_next as n
class Tests(unittest.TestCase):
    def run_case(self, results, names, error=None):
        with tempfile.TemporaryDirectory() as tmp, patch.object(n.time,'sleep'), patch.object(n.subprocess,'run',side_effect=results) as read, patch.object(n,'snapshot_names',side_effect=names), patch.object(n,'reconcile',side_effect=error) as reconcile:
            if error:
                with self.assertRaises(ValueError): n.automatic_readback(Path(tmp),'tx')
                return read.call_count,reconcile.call_count
            return n.automatic_readback(Path(tmp),'tx'),read.call_count,reconcile.call_count
    def test_success(self):
        self.assertEqual(self.run_case([types.SimpleNamespace(returncode=0)],[{'old'},{'old','new'}]),(True,1,1))
    def test_retry(self):
        self.assertEqual(self.run_case([types.SimpleNamespace(returncode=1),types.SimpleNamespace(returncode=0)],[set(),set(),{'new'}]),(True,2,1))
    def test_mismatch(self):
        self.assertEqual(self.run_case([types.SimpleNamespace(returncode=0)],[set(),{'new'}],ValueError('mismatch')),(1,1))
    def test_exhausted(self):
        self.assertEqual(self.run_case([types.SimpleNamespace(returncode=1)]*3,[set()]*4),(False,3,0))
    def test_ambiguous(self):
        self.assertEqual(self.run_case([types.SimpleNamespace(returncode=0)],[set(),{'a','b'}]),(False,1,0))
    def test_timeout(self):
        self.assertEqual(self.run_case([n.subprocess.TimeoutExpired('read',90)],[set()]),(False,1,0))
if __name__=='__main__': unittest.main(verbosity=2)
