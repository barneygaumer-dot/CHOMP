import unittest
from chomp.core.channel_patch import patch_channels
from chomp.core.serializer import patch_record
from chomp.core.next_image import build
from verify_next import verify,sha
class ChannelEnums(unittest.TestCase):
    def test_roundtrip(self):
        a=bytearray(b'\xff'*188416); r=bytearray(48); r[2]=1; r[19]=0x35; a[4096:4144]=r; a=bytes(a)
        old=dict(channel=1,name='',rx_mhz='145.000000',tx_mhz='145.000000',rx_tone='Off',tx_tone='Off',power='Low',bandwidth='Wide',scan='Add')
        for power,bandwidth,scan in [('High','Narrow','Remove'),('Low','Wide','Add')]:
            changes=dict(power=power,bandwidth=bandwidth,scan=scan); p={'channels':{'1':changes}}
            b=build(a,p); edited=dict(old,**changes); expected,_=patch_record(a[4096:4144],old,edited); self.assertEqual(b[4096:4144],expected)
            self.assertEqual(b[4115]&127,0x35)
            def report(x):
                d=[dict(offset=i,before=u,after=v) for i,(u,v) in enumerate(zip(a,x)) if u!=v]; return dict(type='CHOMP-NEXT-IMAGE-PREVIEW',radio_write_authorized=False,source_sha256=sha(a),candidate_sha256=sha(x),intent=p,differences=d,modified_bytes=len(d))
            verify(a,b,report(b)); bad=bytearray(b); bad[4115]^=1
            with self.assertRaises(ValueError): verify(a,bad,report(bad))
            a=b; old=edited
