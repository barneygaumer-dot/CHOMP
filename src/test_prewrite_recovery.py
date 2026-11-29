import json, tempfile, unittest, sys, types, os
from pathlib import Path
from unittest.mock import patch
try: import serial
except ImportError: sys.modules['serial']=types.ModuleType('serial')
import write_next as n
class Recovery(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup); self.root=Path(self.tmp.name)
        self.old='20261119T054100_344422Z'; self.new='20261120T050725_333369Z'
        self.a=bytes(188416); self.b=b'\x01'+self.a[1:]
        self.d=self.root/'transactions'/'test'; self.d.mkdir(parents=True)
        for name,data in [(self.old,self.a),(self.new,self.b)]:
            p=self.root/'backups'/name; p.mkdir(parents=True); (p/'radio_config.bin').write_bytes(data)
        self.j=dict(mode='LIVE_DYNAMIC',state='ABORTED_BEFORE_WRITE',blocks={},automatic_retry=False,automatic_recovery=False,error='Live baseline differs; no writes sent',source_snapshot=self.old,candidate_sha256=n.sha(self.b))
        (self.d/'candidate.bin').write_bytes(self.b); (self.d/'prewrite.bin').write_bytes(self.b)
        self.save(); self.mock=patch.object(n,'baseline',side_effect=lambda root,name:(root/'backups'/name/'radio_config.bin').read_bytes()); self.mock.start(); self.addCleanup(self.mock.stop)
    def save(self):
        p=self.d/'journal.json'; p.write_text(json.dumps(self.j)); os.utime(p,(1,1))
    def test_safe(self): n.gate(self.root); self.assertFalse((self.d/'resolution.json').exists())
    def test_nonempty(self):
        self.j['blocks']={'0':'OUTCOME_UNKNOWN'}; self.save()
        with self.assertRaises(ValueError): n.gate(self.root)
    def test_no_fresh(self):
        p=self.root/'backups'/self.new/'radio_config.bin'; os.utime(p,(0,0))
        with self.assertRaises(ValueError): n.gate(self.root)
    def test_tamper(self):
        (self.d/'candidate.bin').write_bytes(self.a)
        with self.assertRaises(ValueError): n.gate(self.root)
    def test_stale(self):
        with self.assertRaises(ValueError): n.require_latest(self.root,self.old)
        n.require_latest(self.root,self.new)
    def test_uncertain(self):
        self.j['state']='OUTCOME_UNCERTAIN'; self.save()
        with self.assertRaises(FileNotFoundError): n.gate(self.root)

class HandshakeRecovery(Recovery):
    def setUp(self):
        super().setUp()
        self.j['error']='Handshake rejected'; self.save()
        (self.d/'prewrite.bin').unlink()
        (self.root/'backups'/self.new/'radio_config.bin').write_bytes(self.a)
    def test_mismatch(self):
        (self.root/'backups'/self.new/'radio_config.bin').write_bytes(self.b)
        with self.assertRaises(ValueError): n.gate(self.root)
    def test_unexpected_prewrite(self):
        (self.d/'prewrite.bin').write_bytes(self.a)
        with self.assertRaises(ValueError): n.gate(self.root)
    def test_unexpected_hash(self):
        self.j['prewrite_sha256']=n.sha(self.a); self.save()
        with self.assertRaises(ValueError): n.gate(self.root)
    def test_unknown_error(self):
        self.j['error']='Unknown'; self.save()
        with self.assertRaises(ValueError): n.gate(self.root)
    def test_later_write(self):
        p=self.root/'backups'/'20261121T050725_333369Z'; p.mkdir(); (p/'radio_config.bin').write_bytes(self.b)
        n.gate(self.root)
    def test_active_lock(self):
        (self.root/'transactions'/'dynamic-write.lock').touch()
        with self.assertRaises(ValueError): n.gate(self.root)
    def test_journal_preserved(self):
        before=(self.d/'journal.json').read_bytes(); n.gate(self.root)
        self.assertEqual(before,(self.d/'journal.json').read_bytes())

if __name__=='__main__': unittest.main()
