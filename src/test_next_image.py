import sys, unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from chomp.core.next_image import build
class Tests(unittest.TestCase):
    def setUp(self):
        self.b=bytearray(b'\xff'*188416); self.b[220]=14; self.b[184320+9]=1; self.b=bytes(self.b)
    def test_settings(self):
        t=build(self.b,{'settings':{'contrast':15}}); self.assertEqual([i for i,(a,b) in enumerate(zip(self.b,t)) if a!=b],[220])
    def test_name(self):
        t=build(self.b,{'broadcast_names':{'1':'Test'}}); self.assertEqual(t[184336:184352],b'Test'.ljust(16,b'\xff')); self.assertEqual(t[:184336],self.b[:184336]); self.assertEqual(t[184352:],self.b[184352:])
    def test_invalid(self):
        for p in ({'settings':{'contrast':31}}, {'broadcast_names':{'2':'Test'}},{'broadcast_names':{'1':'x'*17}}, {'channels':{}}, {}):
            with self.subTest(p=p),self.assertRaises(ValueError): build(self.b,p)
if __name__=='__main__': unittest.main()
