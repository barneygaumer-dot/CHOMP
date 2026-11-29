"""Exercise the actual ProgrammingCenter.capture method without a Qt event loop."""
import csv, sys, types, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from test_unified import Unified
try:
    import PySide6.QtWidgets
except ImportError:
    qt=types.ModuleType('PySide6'); widgets=types.ModuleType('PySide6.QtWidgets')
    for k in ('QWidget','QVBoxLayout','QLabel','QPushButton','QPlainTextEdit','QMessageBox'): setattr(widgets,k,type(k,(),{}))
    qt.QtWidgets=widgets; sys.modules.update({'PySide6':qt,'PySide6.QtWidgets':widgets})
from chomp.gui.views import programming as gui
from chomp.core.next_image import build
from chomp.core.serializer import ALL_FIELDS

class Live(unittest.TestCase):
    def setUp(self):
        fixture=Unified(); fixture.setUp(); self.a=fixture.a; self.plan=fixture.plan; self.rows=fixture.rows
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        root=Path(self.tmp.name); (root/'recon').mkdir()
        with (root/'recon/decoded_channels_v032.csv').open('w',newline='') as f:
            writer=csv.DictWriter(f,fieldnames=ALL_FIELDS); writer.writeheader(); writer.writerows(self.rows)
        self.name='snapshot'; self.b=build(self.a,self.plan)
        def editor(original,working):return types.SimpleNamespace(snapshot=self.name,original=original,working=working,dirty=True)
        self.w=types.SimpleNamespace(general=editor(self.a[:4096],dict(self.plan['settings'])),editor=editor(self.rows,[dict(self.rows[0],name='Test')]),zones=editor(self.a[53248:184320],self.b[53248:184320]),broadcast=editor(self.a[184320:],self.b[184320:]))
        self.w.general.candidate=lambda p:build(self.a,{'settings':p})[:4096] if p else self.a[:4096]
        self.w.zones.validate=lambda data:None
        self.center=types.SimpleNamespace(window=self.w)
        for k,v in {'ROOT':root,'verify_provenance':lambda:(True,self.name),'snapshots':lambda:[root/self.name],'snapshot':lambda *args:self.a}.items():
            p=patch.object(gui,k,v); p.start(); self.addCleanup(p.stop)
    def capture(self):return gui.ProgrammingCenter.capture(self.center)
    def test_all_dirty_combinations(self):
        for mask in range(16):
            for i,e in enumerate((self.w.general,self.w.editor,self.w.zones,self.w.broadcast)):e.dirty=bool(mask&(1<<i))
            self.assertEqual(self.capture(),(self.name,self.plan,self.b))
    def test_after_build_edit(self):
        old=self.capture(); self.w.general.working['contrast']=15; new=self.capture(); self.assertNotEqual(old,new); self.assertEqual(old[1]['settings']['contrast'],14)
    def test_mixed_snapshot(self):
        self.w.zones.snapshot='old'
        with self.assertRaises(ValueError):self.capture()
    def test_baseline_mismatch(self):
        self.w.broadcast.original=b'bad'
        with self.assertRaises(ValueError):self.capture()
    def test_reverted_region(self):
        self.w.general.working={}; p=dict(self.plan); del p['settings']; self.assertEqual(self.capture(),(self.name,p,build(self.a,p)))
    def test_incomplete_candidate(self):
        p={'broadcast':self.plan['broadcast']}; self.assertNotEqual(self.capture(),(self.name,p,build(self.a,p)))
if __name__=='__main__':unittest.main()
