import sys,types,unittest,tempfile
from pathlib import Path
from unittest.mock import patch
try: import serial
except ImportError: sys.modules['serial']=types.ModuleType('serial')
import write_next as n
class Tests(unittest.TestCase):
    def test_approval(self):
        with patch.object(n,'load',return_value=(b'a',b'b',{})),patch.object(n,'gate') as gate:
            with self.assertRaises(ValueError): n.run(Path('.'),'.','wrong')
            gate.assert_not_called()
    def test_unresolved(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp); (p/'transactions'/'pending').mkdir(parents=True)
            with self.assertRaises(FileNotFoundError): n.gate(p)
    def test_lock(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp); (p/'transactions').mkdir(); (p/'transactions'/'dynamic-write.lock').touch()
            with self.assertRaises(ValueError): n.gate(p)
    def test_legacy_lock(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp); (p/"transactions").mkdir(); (p/"transactions"/"contrast-trial.lock").touch()
            with self.assertRaises(ValueError): n.gate(p)
    def test_empty(self):
        with tempfile.TemporaryDirectory() as tmp: n.gate(Path(tmp))
if __name__=='__main__': unittest.main(verbosity=2)
