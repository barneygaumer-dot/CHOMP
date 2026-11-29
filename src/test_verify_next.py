import sys,unittest,copy
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from verify_next import verify,sha
from chomp.core.next_image import build
class Tests(unittest.TestCase):
    def setUp(self):
        a=bytearray(b'\xff'*188416); a[220]=14; a[184425]=1; self.a=bytes(a)
        self.plan={'settings':{'contrast':15},'broadcast_names':{'4':'WHO 1040'}}; self.b=build(self.a,self.plan)
        self.r={'type':'CHOMP-NEXT-IMAGE-PREVIEW','radio_write_authorized':False,'source_sha256':sha(self.a),'candidate_sha256':sha(self.b),'intent':self.plan,'differences':[{'offset':i,'before':x,'after':y} for i,(x,y) in enumerate(zip(self.a,self.b)) if x!=y]}; self.r['modified_bytes']=len(self.r['differences'])
    def test_valid(self): self.assertTrue(verify(self.a,self.b,self.r)['verified'])
    def test_tamper(self):
        b=bytearray(self.b); b[4000]=0; r=copy.deepcopy(self.r); r['candidate_sha256']=sha(b)
        with self.assertRaises(ValueError): verify(self.a,b,r)
    def test_report(self):
        for k,v in [('modified_bytes',0),('radio_write_authorized',True),('source_sha256','bad'),('differences',[])]:
            r=copy.deepcopy(self.r); r[k]=v
            with self.subTest(k=k),self.assertRaises(ValueError): verify(self.a,self.b,r)
    def test_intent(self):
        r=copy.deepcopy(self.r); r['intent']['settings']['contrast']=16
        with self.assertRaises(ValueError): verify(self.a,self.b,r)
if __name__=='__main__': unittest.main()
