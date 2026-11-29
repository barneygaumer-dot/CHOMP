"""Offline zone workspace and independent candidate verification."""
import hashlib
import json
import os
import sys
import subprocess
import tempfile
from pathlib import Path
from datetime import datetime, timezone
from PySide6.QtCore import Signal, QSettings
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QTableWidget, QTableWidgetItem, QListWidget, QListWidgetItem,
    QLineEdit, QMessageBox, QFileDialog, QAbstractItemView, QDialog, QPlainTextEdit)
from PySide6.QtCore import Qt
from chomp.core.backend import ROOT, verify_snapshot, load_csv
from chomp.core.provenance import verify_provenance
from chomp.core.versioning import next_version
from chomp.core.zone_encoder import (decode_database, decode_zone, patch_zone,
    duplicate_zone, clear_zone, binary_diff, orphan_channels)

def digest(data): return hashlib.sha256(data).hexdigest()

def require(ok, message):
    if not ok: raise ValueError(message)

class ZoneEditor(QWidget):
    dirtyChanged = Signal(bool)
    programRequested = Signal(str)
    def __init__(self):
        super().__init__()
        self.snapshot = self.filename = None
        self.original = self.working = self.saved = b''
        self.active = {}
        self.zone = 1
        self.busy = False
        self.settings = QSettings('CHOMP', 'CHOMP')
        layout = QVBoxLayout(self)
        bar = QHBoxLayout(); layout.addLayout(bar)
        self.buttons = []
        for text, fn in [('Open',self.open_workspace),('Save',self.save),('Save As',self.save_as),('Revert',self.revert),('Duplicate',self.duplicate),('Clear',self.clear),('Build & Verify',self.build)]:
            b=QPushButton(text); b.clicked.connect(fn); bar.addWidget(b); self.buttons.append(b)
        self.summary=QLabel('No verified snapshot'); layout.addWidget(self.summary)
        self.table=QTableWidget(0,4); self.table.setHorizontalHeaderLabels(['Zone','Name','Members','Status'])
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.currentCellChanged.connect(self.select_zone); layout.addWidget(self.table)
        row=QHBoxLayout(); layout.addLayout(row); row.addWidget(QLabel('Zone name:'))
        self.name=QLineEdit(); row.addWidget(self.name)
        b=QPushButton('Apply name / Create'); b.clicked.connect(self.rename); row.addWidget(b); self.buttons.append(b)
        panes=QHBoxLayout(); layout.addLayout(panes)
        for label, attr in [('Available active channels','available'),('Assigned channels (ordered)','assigned')]:
            col=QVBoxLayout(); panes.addLayout(col); col.addWidget(QLabel(label)); w=QListWidget(); setattr(self,attr,w); col.addWidget(w)
        moves=QHBoxLayout(); layout.addLayout(moves)
        for label,fn in [('Add',self.add),('Remove',self.remove),('Move up',lambda:self.move(-1)),('Move down',lambda:self.move(1))]:
            b=QPushButton(label); b.clicked.connect(fn); moves.addWidget(b); self.buttons.append(b)
        self.render()
    @property
    def dirty(self): return self.working != self.saved
    def key(self): return f'zones/last_workspace/{self.snapshot}'
    def reload(self, *, adopt_verified=False):
        ok,snapshot=verify_provenance(); require(ok,str(snapshot))
        path=ROOT/'backups'/snapshot
        require(all(s=='VERIFIED' for _,_,s in verify_snapshot(path)), 'Snapshot verification failed')
        data=(path/'zones.bin').read_bytes(); channels=(path/'channels.bin').read_bytes()
        require(len(channels)==49152,'Invalid channel database size')
        ids={i+1 for i in range(1024) if channels[i*48+2]==1}
        _,rows=load_csv('Channels'); active={int(r['channel']):r['name'] for r in rows}
        require(ids==set(active),'Channel inventory mismatch')
        decode_database(data)
        if snapshot==self.snapshot:
            require(data==self.original,'Source changed'); return
        if not adopt_verified and not self.guard_unsaved():return
        self.snapshot=snapshot; self.active=active; self.original=self.saved=self.working=data; self.filename=None; self.zone=1
        name=self.settings.value(self.key(),'',type=str)
        if name and not adopt_verified:
            try: self.read_workspace(name)
            except Exception as exc: QMessageBox.warning(self,'Zone restore failed',str(exc))
        self.render()
    def render(self):
        self.busy=True
        try:
            for b in self.buttons:b.setEnabled(bool(self.working))
            self.table.setRowCount(0); self.available.clear(); self.assigned.clear()
            if not self.working:return
            zones=decode_database(self.working); self.table.setRowCount(256)
            for i,z in enumerate(zones):
                for j,value in enumerate((z['zone'],z['name'],z['count'],'POPULATED' if z['count'] else 'EMPTY')): self.table.setItem(i,j,QTableWidgetItem(str(value)))
            self.table.selectRow(self.zone-1)
            z=zones[self.zone-1]; self.name.setText(z['name'])
            for ch in sorted(set(self.active)-set(z['members'])): self.item(self.available,ch)
            for ch in z['members']: self.item(self.assigned,ch)
            orphans=orphan_channels(self.working,self.active)
            self.summary.setText(f'Snapshot: {self.snapshot} | {"MODIFIED" if self.dirty else "CLEAN"} | Unassigned: {len(orphans)} | {self.filename.name if self.filename else "UNSAVED"} | VERIFIED ZONE EDITS')
            self.summary.setToolTip('Unassigned: '+', '.join(map(str,orphans)))
        finally: self.busy=False; self.dirtyChanged.emit(self.dirty)
    def item(self,widget,ch):
        item=QListWidgetItem(f'CH{ch:03d}  {self.active.get(ch,"INACTIVE")}'); item.setData(Qt.ItemDataRole.UserRole,ch); widget.addItem(item)
    def select_zone(self,row,*args):
        if not self.busy and row>=0: self.zone=row+1; self.render()
    def change(self,**kw):
        try: self.working=patch_zone(self.working,self.zone,active_channels=self.active,**kw); self.render()
        except Exception as exc: QMessageBox.warning(self,'Zone edit rejected',str(exc))
    def rename(self): self.change(name=self.name.text())
    def members(self): return decode_zone(self.working,self.zone)['members']
    def add(self):
        item=self.available.currentItem()
        if item:self.change(members=self.members()+[item.data(Qt.ItemDataRole.UserRole)])
    def remove(self):
        i=self.assigned.currentRow()
        if i>=0:
            m=self.members(); m.pop(i); self.change(members=m)
    def move(self,delta):
        i=self.assigned.currentRow(); m=self.members(); j=i+delta
        if 0<=i<len(m) and 0<=j<len(m): m[i],m[j]=m[j],m[i]; self.change(members=m); self.assigned.setCurrentRow(j)
    def duplicate(self):
        from PySide6.QtWidgets import QInputDialog
        target,ok=QInputDialog.getInt(self,'Duplicate zone','Target empty zone',min(self.zone+1,256),1,256)
        if ok:
            try:self.working=duplicate_zone(self.working,self.zone,target,active_channels=self.active); self.zone=target; self.render()
            except Exception as exc: QMessageBox.warning(self,'Duplicate rejected',str(exc))
    def clear(self):
        if QMessageBox.question(self,'Clear zone','Reset name and remove memberships?')==QMessageBox.StandardButton.Yes:
            self.working=clear_zone(self.working,self.zone,reset_name=True); self.render()
    def validate(self,data):
        for i,z in enumerate(decode_database(data)):
            start=i*512; a=self.original[start:start+512]; b=data[start:start+512]
            require(a[2:4]==b[2:4] and a[420:]==b[420:],'Protected zone bytes changed')
            require(set(z['members'])<=set(self.active),'Inactive channel reference')
    def read_workspace(self,name):
        p=Path(name); obj=json.loads(p.read_text()); require(obj['type']=='CHOMP-ZONES' and obj['radio']=='RT-860G','Invalid workspace')
        require(obj['source_snapshot']==self.snapshot and obj['source_sha256']==digest(self.original),'Source mismatch')
        data=bytes.fromhex(obj['zones_hex']); require(digest(data)==obj['zones_sha256'],'Workspace checksum mismatch'); self.validate(data)
        self.working=self.saved=data; self.filename=p.resolve(); self.settings.setValue(self.key(),str(self.filename)); self.settings.sync()
    def open_workspace(self):
        if not self.guard_unsaved():return
        name,_=QFileDialog.getOpenFileName(self,'Open zones',str(ROOT/'configurations'),'CHOMP (*.json)')
        if name:
            try:self.read_workspace(name); self.render()
            except Exception as exc:QMessageBox.warning(self,'Open failed',str(exc))
    def save(self):
        if not self.filename:return self.save_as()
        return self.write(self.filename) if self.dirty else True
    def save_as(self):
        name,_=QFileDialog.getSaveFileName(self,'Save zones',str(ROOT/'configurations'/'zones.chomp.json'),'CHOMP (*.json)')
        return self.write(name) if name else False
    def write(self,name):
        tmp=None
        try:
            path=Path(name).resolve(); require(not path.is_relative_to((ROOT/'backups').resolve()),'Backup directory protected')
            self.validate(self.working); path,revision=next_version(path)
            obj={'type':'CHOMP-ZONES','radio':'RT-860G','revision':revision,'source_snapshot':self.snapshot,'source_sha256':digest(self.original),'zones_sha256':digest(self.working),'zones_hex':self.working.hex()}
            with tempfile.NamedTemporaryFile(mode='w',dir=path.parent,delete=False) as f:
                tmp=Path(f.name); json.dump(obj,f); f.flush(); os.fsync(f.fileno())
            os.link(tmp,path); self.filename=path; self.saved=self.working; self.settings.setValue(self.key(),str(path)); self.settings.sync(); self.render(); return True
        except Exception as exc:QMessageBox.warning(self,'Save failed',str(exc)); return False
        finally:
            if tmp:tmp.unlink(missing_ok=True)
    def revert(self):
        if self.dirty and QMessageBox.question(self,'Revert','Discard unsaved zone edits?')==QMessageBox.StandardButton.Yes:self.working=self.saved; self.render()
    def guard_unsaved(self):
        if not self.dirty:return True
        a=QMessageBox.warning(self,'Unsaved zones','Save zone edits?',QMessageBox.StandardButton.Save|QMessageBox.StandardButton.Discard|QMessageBox.StandardButton.Cancel)
        return self.save() if a==QMessageBox.StandardButton.Save else a==QMessageBox.StandardButton.Discard
    def build(self):
        self.programRequested.emit("")
