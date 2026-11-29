import unittest
from chomp.core.gui_integrity import inventory_sort_key, verify_adoption
class Integrity(unittest.TestCase):
    def test_channels(self):
        values=list(map(str,range(27,0,-1)))
        self.assertEqual(sorted(values,key=lambda x:inventory_sort_key('channel',x)),list(map(str,range(1,28))))
    def test_frequency(self):
        self.assertEqual(sorted(['100.1','9.9','93.3'],key=lambda x:inventory_sort_key('rx_mhz',x)),['9.9','93.3','100.1'])
    def test_offset(self):
        self.assertEqual(sorted(['0','-2','-100'],key=lambda x:inventory_sort_key('offset_hz',x)),['-100','-2','0'])
    def test_invalid(self):
        self.assertEqual(sorted(['NaN','2',''],key=lambda x:inventory_sort_key('channel',x)),['2','','NaN'])
    def test_adopt(self):
        b=bytes(188416); verify_adoption((1,),(1,),b,b)
    def test_changed_working(self):
        b=bytes(188416)
        with self.assertRaises(ValueError):verify_adoption((1,),(2,),b,b)
    def test_changed_readback(self):
        b=bytes(188416)
        with self.assertRaises(ValueError):verify_adoption(1,1,b,b[:-1]+b'x')
    def test_short(self):
        with self.assertRaises(ValueError):verify_adoption(1,1,b'',b'')
if __name__=='__main__':unittest.main()
