import unittest
from chomp.core.next_image import build
from verify_next import verify,sha
class Tests(unittest.TestCase):
    def setUp(self):
        a=bytearray(b'\xff'*188416); a[4096:4144]=bytes(range(48)); self.a=bytes(a)
    def report(self,b,p):
        d=[dict(offset=i,before=x,after=y) for i,(x,y) in enumerate(zip(self.a,b)) if x!=y]
        return dict(type='CHOMP-NEXT-IMAGE-PREVIEW',radio_write_authorized=False,source_sha256=sha(self.a),candidate_sha256=sha(b),intent=p,differences=d,modified_bytes=len(d))
    def test_fields(self):
        p={'channels':{'1':dict(name='Test',rx_mhz='145.500000',tx_mhz='145.500000',rx_tone='141.3 Hz',tx_tone='D023N')}}; b=build(self.a,p); verify(self.a,b,self.report(b,p)); self.assertEqual(b[4112:4128],self.a[4112:4128]); self.assertEqual(b[4144:],self.a[4144:])
    def test_reject(self):
        for k,c in [('2',{'name':'x'}),('1',{'power':'Turbo'}),('1',{'rx_mhz':'1.000001'}),('1',{'rx_tone':'D999N'}),('01',{'name':'x'})]:
            with self.subTest(k=k,c=c),self.assertRaises(ValueError): build(self.a,{'channels':{k:c}})
    def test_tamper(self):
        p={'channels':{'1':{'name':'X'}}}; b=bytearray(build(self.a,p)); b[4116]=0
        with self.assertRaises(ValueError):verify(self.a,b,self.report(b,p))
    def test_wrong_intent(self):
        p={'channels':{'1':{'rx_tone':'141.3 Hz'}}}; b=build(self.a,p); q={'channels':{'1':{'rx_tone':'127.3 Hz'}}}
        with self.assertRaises(ValueError):verify(self.a,b,self.report(b,q))
