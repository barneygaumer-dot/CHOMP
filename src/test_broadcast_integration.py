import unittest
from chomp.core.next_image import build
from verify_next import verify,sha
class Tests(unittest.TestCase):
    def setUp(self):
        self.a=b'\xff'*188416
        self.fields=dict(band_index=2,mode_index=1,step_index=0,bandwidth_index=3,attenuation_index=0,bfo=0,frequency_hz=1040000,name='WHO')
    def report(self,a,b,plan):
        diff=[dict(offset=i,before=x,after=y) for i,(x,y) in enumerate(zip(a,b)) if x!=y]
        return dict(type='CHOMP-NEXT-IMAGE-PREVIEW',radio_write_authorized=False,source_sha256=sha(a),candidate_sha256=sha(b),intent=plan,differences=diff,modified_bytes=len(diff))
    def apply(self,a,fields):
        p={'broadcast':{'4':fields}}; b=build(a,p); verify(a,b,self.report(a,b,p)); return b
    def test_add_edit_delete(self):
        b=self.apply(self.a,self.fields); c=self.apply(b,{'frequency_hz':1050000,'name':'Test'}); self.assertEqual(self.apply(c,{'active':False}),self.a)
    def test_preserve(self):
        b=bytearray(self.apply(self.a,self.fields)); b[184426]=42; b=bytes(b); c=self.apply(b,{'bfo':-20}); self.assertEqual(c[184426],42)
    def test_tamper(self):
        p={'broadcast':{'4':self.fields}}; b=bytearray(build(self.a,p)); b[184426]=0
        with self.assertRaises(ValueError):verify(self.a,b,self.report(self.a,b,p))
    def test_invalid(self):
        for changes in ({'frequency_hz':1040001},{'mode_index':0},{'step_index':8},{'name':'x'*17}):
            p={'broadcast':{'4':dict(self.fields,**changes)}}
            with self.assertRaises(ValueError):build(self.a,p)
    def test_bands(self):
        for band,mode,hz in [(0,0,105900000),(1,1,2300000),(2,1,1040000),(3,1,200000)]:self.apply(self.a,dict(self.fields,band_index=band,mode_index=mode,frequency_hz=hz))
