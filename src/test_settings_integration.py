import hashlib,json,tempfile,unittest,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from chomp.core.next_image import publish,snapshot,REGIONS
from verify_next import baseline,verify
class Integration(unittest.TestCase):
    def test_dynamic_all_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); (root/'candidates').mkdir(); name='20261119T061327_050761Z'; p=root/'backups'/name; p.mkdir(parents=True)
            parts={n+'.bin':bytes(s) for n,s in REGIONS}; parts['radio_config.bin']=b''.join(parts.values())
            for n,b in parts.items(): (p/n).write_bytes(b)
            (p/'SHA256SUMS').write_text(''.join(f'{hashlib.sha256(b).hexdigest()}  {n}\n' for n,b in parts.items()))
            intent={'contrast':15,'squelch':5,'tx_mic':15,'rx_speaker':60,'rx_dac':15,'brightness':6}
            d,r=publish(root,name,{'settings':intent,'broadcast_names':{}}); a=baseline(root,name); b=(d/'radio_config.bin').read_bytes(); v=verify(a,b,r)
            self.assertEqual(v['modified_bytes'],6); self.assertEqual(v['preserved_bytes'],188410); self.assertFalse(v['radio_write_authorized']); self.assertEqual(snapshot(root,name),a)
            bad=bytearray(b); bad[4000]=1
            with self.assertRaises(ValueError): verify(a,bytes(bad),r)
            (p/'configuration.bin').write_bytes(b'\xff'*4096)
            with self.assertRaises(ValueError): snapshot(root,name)
if __name__=='__main__': unittest.main()
