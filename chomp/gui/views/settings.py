"""Offline General Settings editor; no serial operations."""
import hashlib
import json
import os
import tempfile
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from PySide6.QtCore import QSettings, Signal
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QLabel,QPushButton,QTableWidget,QTableWidgetItem,QSpinBox,QFileDialog,QMessageBox,QHeaderView)
from chomp.core.backend import ROOT, verify_snapshot
from chomp.core.provenance import verify_provenance
from chomp.core.versioning import next_version
from chomp.core.settings_encoder import FIELDS, decode, patch
from chomp.core.next_image import snapshot as load_image, publish
LABELS={'contrast':'Display contrast','squelch':'Squelch','tx_mic':'TX microphone gain','rx_speaker':'RX speaker level','rx_dac':'RX DAC level','brightness':'Display brightness'}
def digest(data): return hashlib.sha256(data).hexdigest()
def require(ok,msg):
    if not ok: raise ValueError(msg)

class SettingsEditor(QWidget):
    dirtyChanged=Signal(bool)
    programRequested=Signal(str)
    def __init__(self):
        super().__init__(); self.snapshot=None; self.original=None; self.saved={}; self.working={}; self.filename=None; self.busy=False
        self.settings=QSettings('CHOMP','CHOMP'); layout=QVBoxLayout(self)
        layout.addWidget(QLabel('General Settings — six mapped numeric fields | VERIFIED CANDIDATES ONLY'))
        self.summary=QLabel(); layout.addWidget(self.summary)
        bar=QHBoxLayout(); layout.addLayout(bar); self.buttons=[]
        for label,fn in [('Open',self.open_workspace),('Save',self.save),('Save As',self.save_as),('Revert',self.revert),('Build & Verify',self.build)]:
            b=QPushButton(label); b.clicked.connect(fn); bar.addWidget(b); self.buttons.append(b)
        self.table=QTableWidget(0,4); self.table.setHorizontalHeaderLabels(['Setting','Offset','Original','Working']); self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch); layout.addWidget(self.table)
        self.render()
    @property
    def dirty(self): return self.working!=self.saved
    def key(self): return f'general_settings/last_workspace/{self.snapshot}'
    def baseline(self):
        ok,snapshot=verify_provenance(); require(ok,str(snapshot)); path=ROOT/'backups'/snapshot
        results=verify_snapshot(path); require(len(results)==4 and all(s=='VERIFIED' for _,_,s in results),'Snapshot verification failed')
        data=load_image(ROOT,snapshot)[:4096]
        values=decode(data); require(all(0<=values[k]<=v[1] for k,v in FIELDS.items()),'Baseline contains unsupported values'); return snapshot,data
    def reload(self, *, adopt_verified=False):
        snapshot,data=self.baseline()
        if snapshot==self.snapshot:
            require(data==self.original,'Source changed'); return
        if not adopt_verified and not self.guard_unsaved(): return
        self.snapshot=snapshot; self.original=data; self.working=self.saved={}; self.filename=None
        name=self.settings.value(self.key(),'',type=str)
        if name and not adopt_verified:
            try: self.read_workspace(name)
            except Exception as exc: QMessageBox.warning(self,'Restore failed',str(exc))
        self.render()
    def render(self):
        self.busy=True; self.table.setRowCount(0)
        try:
            for b in self.buttons: b.setEnabled(self.original is not None)
            if self.original is None: self.summary.setText('No verified settings baseline'); return
            values=decode(self.original); self.table.setRowCount(len(FIELDS))
            for row,(key,(offset,limit)) in enumerate(FIELDS.items()):
                for col,text in enumerate((LABELS[key],f'0x{offset:04X}',str(values[key]))):
                    item=QTableWidgetItem(text); item.setFlags(item.flags() & ~__import__('PySide6.QtCore',fromlist=['Qt']).Qt.ItemFlag.ItemIsEditable); self.table.setItem(row,col,item)
                spin=QSpinBox(); spin.setRange(0,limit); spin.setValue(self.working.get(key,values[key])); spin.valueChanged.connect(lambda value,k=key:self.change(k,value)); self.table.setCellWidget(row,3,spin)
        finally:
            self.busy=False; self.status()
    def status(self):
        if self.original is not None: self.summary.setText(f'{self.snapshot} | {len(self.working)} modified fields | '+('Unsaved changes' if self.dirty else 'Clean')+' | Explicit programming approval required')
        self.dirtyChanged.emit(self.dirty)
    def change(self,key,value):
        if self.busy:return
        self.working=dict(self.working)
        if value==decode(self.original)[key]: self.working.pop(key,None)
        else:self.working[key]=value
        self.status()
    def candidate(self,intent): return patch(self.original,intent) if intent else self.original
    def read_workspace(self,name):
        p=Path(name); obj=json.loads(p.read_text()); require(obj['type']=='CHOMP-SETTINGS' and obj['radio']=='RT-860G','Invalid workspace'); require(obj['source_snapshot']==self.snapshot and obj['source_sha256']==digest(self.original),'Source mismatch')
        intent=obj['intent']; require(type(intent) is dict,'Invalid intent'); data=self.candidate(intent); require(digest(data)==obj['candidate_sha256'],'Workspace checksum mismatch'); require(all(data[FIELDS[k][0]]!=self.original[FIELDS[k][0]] for k in intent),'Noncanonical intent')
        self.filename=p.resolve(); self.saved=dict(intent); self.working=dict(intent); self.remember()
    def remember(self): self.settings.setValue(self.key(),str(self.filename)); self.settings.sync()
    def open_workspace(self):
        if not self.guard_unsaved():return
        name,_=QFileDialog.getOpenFileName(self,'Open settings',str(ROOT/'configurations'),'CHOMP (*.json)')
        if name:
            try:self.read_workspace(name); self.render()
            except Exception as exc:QMessageBox.warning(self,'Open failed',str(exc))
    def save(self): return self.write(self.filename) if self.filename else self.save_as()
    def save_as(self):
        folder=ROOT/'configurations'; folder.mkdir(exist_ok=True)
        name,_=QFileDialog.getSaveFileName(self,'Save settings',str(folder/'settings.chomp.json'),'CHOMP (*.json)'); return self.write(name) if name else False
    def write(self,name):
        tmp=None
        try:
            path=Path(name).resolve(); require(not path.is_relative_to((ROOT/'backups').resolve()),'Backup directory protected'); path,revision=next_version(path)
            obj={'type':'CHOMP-SETTINGS','radio':'RT-860G','revision':revision,'source_snapshot':self.snapshot,'source_sha256':digest(self.original),'candidate_sha256':digest(self.candidate(self.working)),'intent':self.working}
            with tempfile.NamedTemporaryFile(mode='w',dir=path.parent,delete=False) as f:
                tmp=Path(f.name); json.dump(obj,f,indent=2); f.flush(); os.fsync(f.fileno())
            os.link(tmp,path); self.filename=path; self.saved=dict(self.working); self.remember(); self.status(); return True
        except Exception as exc: QMessageBox.warning(self,'Save failed',str(exc)); return False
        finally:
            if tmp:tmp.unlink(missing_ok=True)
    def revert(self):
        if self.dirty and QMessageBox.question(self,'Revert','Discard unsaved settings edits?')==QMessageBox.StandardButton.Yes: self.working=dict(self.saved); self.render()
    def guard_unsaved(self):
        if not self.dirty:return True
        a=QMessageBox.warning(self,'Unsaved settings','Save settings edits?',QMessageBox.StandardButton.Save|QMessageBox.StandardButton.Discard|QMessageBox.StandardButton.Cancel)
        if a==QMessageBox.StandardButton.Save:return self.save()
        if a==QMessageBox.StandardButton.Discard:self.working=dict(self.saved); self.render(); return True
        return False
    def invalidate(self):
        self.snapshot=None; self.original=None; self.saved={}; self.working={}; self.filename=None; self.render()
    def build(self):
        self.programRequested.emit("")
