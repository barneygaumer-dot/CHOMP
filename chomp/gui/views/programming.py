"""Unified programming workspace; transport remains in the main window."""
import csv,json,subprocess,sys
from PySide6.QtWidgets import QWidget,QVBoxLayout,QLabel,QPushButton,QPlainTextEdit,QMessageBox
from chomp.core.backend import ROOT,snapshots
from chomp.core.provenance import verify_provenance
from chomp.core.next_image import snapshot,publish,require
from chomp.core.serializer import ALL_FIELDS
from chomp.core.unified import collect

class ProgrammingCenter(QWidget):
    def __init__(self,window):
        super().__init__(); self.window=window; layout=QVBoxLayout(self)
        layout.addWidget(QLabel('Unified Programming — all four editors, one verified baseline.\nSaved and unsaved working changes are included. No workspace saves required.'))
        b=QPushButton('Build & Verify Unified Candidate'); b.clicked.connect(self.build); layout.addWidget(b)
        self.output=QPlainTextEdit(); self.output.setReadOnly(True); layout.addWidget(self.output)
    def capture(self):
        """Capture all live editor deltas, irrespective of saved/dirty state."""
        w=self.window
        editors=(w.general,w.editor,w.zones,w.broadcast)
        ok,name=verify_provenance(); available=snapshots()
        require(ok and available and name==available[0].name and all(e.snapshot==name for e in editors),'Read Radio and load the same latest snapshot in all editors')
        a=snapshot(ROOT,name)
        require(w.general.original==a[:4096] and w.zones.original==a[53248:184320] and w.broadcast.original==a[184320:],'Workspace baseline mismatch')
        with (ROOT/'recon/decoded_channels_v032.csv').open(newline='',encoding='utf-8') as f:
            rows=[{k:r[k] for k in ALL_FIELDS} for r in csv.DictReader(f)]
        require(rows==w.editor.original,'Channel baseline mismatch')
        from copy import deepcopy
        settings=deepcopy(w.general.working); channels=deepcopy(w.editor.working)
        zones=bytes(w.zones.working); fm=bytes(w.broadcast.working)
        w.zones.validate(zones)
        plan,expected=collect(a,settings,rows,channels,zones,fm)
        require(expected[:4096]==w.general.candidate(settings),'Settings workspace mismatch')
        return name,plan,expected

    def build(self):
        w=self.window
        if w.process is not None:return
        try:
            name,plan,expected=self.capture()
            details=json.dumps(plan,indent=2,ensure_ascii=False)
            self.output.setPlainText('Source: '+name+'\n'+details)
            if QMessageBox.question(self,'Review unified intent',details+'\nBuild offline candidate?',QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,QMessageBox.StandardButton.No)!=QMessageBox.StandardButton.Yes:return
            require(self.capture()==(name,plan,expected),'Workspace changed — rebuild required')
            folder,report=publish(ROOT,name,plan)
            require((folder/'radio_config.bin').read_bytes()==expected,'Candidate mismatch')
            result=subprocess.run([sys.executable,str(ROOT/'src/verify_next.py'),str(folder)],capture_output=True,text=True,timeout=30,check=True)
            verified=json.loads(result.stdout)
            require(verified['verified'] is True and verified['candidate_sha256']==report['candidate_sha256'] and verified['radio_write_authorized'] is False,'Independent verification failed')
            self.output.appendPlainText('\n'+json.dumps(verified,indent=2)+'\n'+str(folder))
            w.write_candidate(str(folder))
        except Exception as e: QMessageBox.warning(self,'Unified build failed',str(e))
