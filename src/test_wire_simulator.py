import sys,tempfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from chomp.core.wire_simulator import *
class Tests(unittest.TestCase):
    def test_frames(self):
        self.assertEqual(frame(82,8),bytes.fromhex("5200085a"))
        self.assertEqual(len(MAP),184)
        self.assertEqual(MAP[-1],(153,3,859))
        self.assertEqual(len(frame(144,0,bytes(1024))),1028)
    def test_transactions(self):
        original=bytes(SIZE); image=original[:220]+b"x"+original[221:]
        with tempfile.TemporaryDirectory() as d:
            for fault in (None,"checksum","truncated","timeout","nak","readback"):
                with self.subTest(fault=fault):
                    j=simulate(original,image,digest(image),Path(d)/str(fault),fault)
                    self.assertEqual(j["state"],"VERIFIED" if fault is None else "ABORTED")
                    self.assertFalse(j["radio_write_authorized"])
                    if fault is None: self.assertEqual(set(j["blocks"].values()),{"READBACK_VERIFIED"})
    def test_gate(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ValueError): simulate(bytes(SIZE),bytes(SIZE),"wrong",Path(d)/"x")
if __name__=="__main__": unittest.main(verbosity=2)
