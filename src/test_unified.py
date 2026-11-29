import unittest
import sys,types
try: import serial.tools.list_ports
except ImportError:
    serial=types.ModuleType("serial"); tools=types.ModuleType("serial.tools"); ports=types.ModuleType("serial.tools.list_ports"); tools.list_ports=ports; serial.tools=tools; sys.modules.update({"serial":serial,"serial.tools":tools,"serial.tools.list_ports":ports})
from chomp.core.unified import collect
from chomp.core.next_image import build
from verify_next import verify,sha
class Unified(unittest.TestCase):
    def setUp(self):
        a=bytearray(b'\xff'*188416); a[220]=13; a[4098]=1
        for i in range(256):
            j=53248+i*512; a[j:j+2]=b'\0\0'; a[j+4:j+20]=f'Zone-{i+1:03d}'.encode().ljust(16,b'\xff')
        a[184320:184330]=bytes([0,0,4,5,0,0,128,0x72,0x24,1]); a[184336:184352]=b'Old'.ljust(16,b'\xff')
        self.a=bytes(a); self.rows=[dict(channel='1',name='',rx_mhz='145.500000',tx_mhz='145.500000',rx_tone='Off',tx_tone='Off',power='Low',bandwidth='Narrow',scan='Add')]
        self.plan={'settings':{'contrast':14},'channels':{'1':{'name':'Test'}},'zones':{'1':{'name':'Local','members':[1]}},'broadcast':{'1':{'name':'Radio'}}}
    def run_collect(self,p):
        b=build(self.a,p); rows=[dict(r) for r in self.rows]; rows[0].update(p.get('channels',{}).get('1',{})); return collect(self.a,p.get('settings',{}),self.rows,rows,b[53248:184320],b[184320:])
    def test_four(self):
        p,b=self.run_collect(self.plan); self.assertEqual(p,self.plan); self.assertEqual(b,build(self.a,p)); d=[dict(offset=i,before=x,after=y) for i,(x,y) in enumerate(zip(self.a,b)) if x!=y]; verify(self.a,b,dict(type='CHOMP-NEXT-IMAGE-PREVIEW',radio_write_authorized=False,source_sha256=sha(self.a),candidate_sha256=sha(b),intent=p,differences=d,modified_bytes=len(d)))
    def test_subsets(self):
        for k,v in self.plan.items():
            with self.subTest(k=k): self.assertEqual(self.run_collect({k:v})[0],{k:v})
    def test_noop(self):
        with self.assertRaises(ValueError):collect(self.a,{},self.rows,self.rows,self.a[53248:184320],self.a[184320:])
    def test_protected(self):
        z=bytearray(self.a[53248:184320]); z[420]=0
        with self.assertRaises(ValueError):collect(self.a,{'contrast':14},self.rows,self.rows,bytes(z),self.a[184320:])
    def test_channel_protected(self):
        with self.assertRaises(ValueError):collect(self.a,{'contrast':14},self.rows,[dict(self.rows[0],power='High')],self.a[53248:184320],self.a[184320:])
    def test_bad_size(self):
        with self.assertRaises(ValueError):collect(self.a,{},self.rows,self.rows,b'',self.a[184320:])
if __name__=='__main__':unittest.main()
