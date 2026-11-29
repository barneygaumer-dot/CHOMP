import sys,tempfile,unittest,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from chomp.core.write_simulator import simulate,digest,SIZE
class Tests(unittest.TestCase):
    def test_faults(self):
        old=bytes(SIZE); new=old[:220]+b'X'+old[221:]
        with tempfile.TemporaryDirectory() as d:
            for i,(fault,state) in enumerate([(None,'VERIFIED'),((16,'timeout'),'ABORTED'),((16,'disconnect'),'ABORTED'),((16,'nack'),'ABORTED'),((16,'corrupt'),'FAILED_READBACK')]):
                p=Path(d)/str(i); result=simulate(old,new,digest(new),p,fault=fault)
                self.assertEqual(result['state'],state); self.assertEqual(result,json.loads((p/'journal.json').read_text())); self.assertFalse(result['radio_write_authorized'])
                if state=='ABORTED': self.assertEqual(result['blocks']['0x0010'],'OUTCOME_UNKNOWN'); self.assertEqual(result['blocks']['0x0011'],'NOT_ATTEMPTED')
    def test_gates(self):
        old=bytes(SIZE)
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'test'
            for image,approval,kwargs in [(old,'bad',{}),(old[:-1],digest(old[:-1]),{}),(b'X'+old[1:],digest(b'X'+old[1:]),{}),(old,digest(old),{'live':b'X'+old[1:]})]:
                with self.assertRaises(ValueError): simulate(old,image,approval,p,**kwargs)
            self.assertFalse(p.exists())
if __name__=='__main__': unittest.main(verbosity=2)
