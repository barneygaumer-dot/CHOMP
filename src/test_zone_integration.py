import unittest
from chomp.core.next_image import build
from verify_next import verify,sha
class Tests(unittest.TestCase):
    def setUp(self):
        a=bytearray(b'\xff'*188416)
        for i in range(3): a[4096+i*48+2]=1
        for i in range(256):
            j=53248+i*512; a[j:j+2]=b'\0\0'; a[j+4:j+20]=f'Zone-{i+1:03d}'.encode().ljust(16,b'\xff')
        a[53248+420]=6; self.a=bytes(a)
    def report(self,a,b,p):
        d=[dict(offset=i,before=x,after=y) for i,(x,y) in enumerate(zip(a,b)) if x!=y]
        return dict(type='CHOMP-NEXT-IMAGE-PREVIEW',radio_write_authorized=False,source_sha256=sha(a),candidate_sha256=sha(b),intent=p,differences=d,modified_bytes=len(d))
    def test_lifecycle(self):
        a=self.a
        for changes in ({'name':'Local'},{'members':[3,1,2]},{'members':[2,3]},{'members':[],'name':'Zone-001'}):
            p={'zones':{'1':changes}}; b=build(a,p); verify(a,b,self.report(a,b,p)); self.assertEqual(a[53248+420:],b[53248+420:]); a=b
        self.assertEqual(a,self.a)
    def test_reject(self):
        for c in ({'members':[4]},{'members':[1,1]},{'members':[True]},{'members':'1'},{'name':None},{'name':'x'*17},{'name':'\n'},{'trailer':0}):
            with self.subTest(c=c),self.assertRaises(ValueError):build(self.a,{'zones':{'1':c}})
    def test_tamper(self):
        p={'zones':{'1':{'members':[1,2]}}}; b=bytearray(build(self.a,p))
        for i in (53250,53668,0,53249):
            c=bytearray(b); c[i]^=1
            with self.subTest(i=i),self.assertRaises(ValueError):verify(self.a,c,self.report(self.a,c,p))
    def test_duplicate(self):
        p={'zones':{'1':{'members':[2,1]},'2':{'name':'Copy','members':[2,1]}}}; b=build(self.a,p); verify(self.a,b,self.report(self.a,b,p))
if __name__=='__main__':unittest.main()
