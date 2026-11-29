import unittest, sys, types
from unittest.mock import patch
# Allow offline tests without pyserial; no physical transport is opened.
try: import serial
except ImportError: sys.modules['serial']=types.ModuleType('serial')
import write_radio as w
class Trial(unittest.TestCase):
    def test_frame(self):
        b=w.frame(144,0,bytes(1024)); self.assertEqual(len(b),1028); self.assertEqual(b[-1],144)
    def test_sequence(self):
        original=bytes(188416); target=original[:220]+b'\x0e'+original[221:]; j={'blocks':{}}; sent=[]
        with patch.object(w,'start'),patch.object(w,'end'),patch.object(w,'read_block',return_value=bytes(1024)) as read,patch.object(w,'send',side_effect=lambda r,b:sent.append(b)),patch.object(w,'read_exact',return_value=b'\x06'):
            with patch('builtins.print'): w.program(None,original,target,j,lambda:None)
        self.assertEqual([c.args[1] for c in read.call_args_list],[0,8]); self.assertEqual(len(sent),184); self.assertEqual(sent[0][223],14); self.assertEqual(sent[-1][:3],b'\x99\x00\x03'); self.assertEqual(set(j['blocks'].values()),{'ACKNOWLEDGED'})
    def test_abort(self):
        j={'blocks':{}}
        with patch.object(w,'start'),patch.object(w,'read_block',return_value=bytes(1024)),patch.object(w,'send') as send,patch.object(w,'read_exact',return_value=b'\x15'):
            with self.assertRaises(RuntimeError): w.program(None,bytes(188416),bytes(188416),j,lambda:None)
        self.assertEqual(send.call_count,1); self.assertEqual(j['blocks'],{'0':'OUTCOME_UNKNOWN'})
    def test_pending(self):
        self.assertEqual(w.failure_state({str(i):'ACKNOWLEDGED' for i in range(184)}),'READBACK_PENDING')
        self.assertEqual(w.failure_state({'0':'OUTCOME_UNKNOWN'}),'OUTCOME_UNCERTAIN')
        self.assertEqual(w.failure_state({}),'ABORTED_BEFORE_WRITE')
if __name__=='__main__': unittest.main(verbosity=2)
