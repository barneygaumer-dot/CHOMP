from PySide6.QtWidgets import QWidget,QVBoxLayout,QLabel,QPushButton,QFileDialog,QMessageBox,QApplication
from chomp.core.backend import ROOT,VERSION
from chomp.core.updater import inspect,install,rollback
class Setup(QWidget):
    def __init__(self,window):
        super().__init__(); self.window=window; layout=QVBoxLayout(self)
        layout.addWidget(QLabel(f'CHOMP {VERSION}\nInstallation: {ROOT}\nRadio: RT-860G | Writes locked\nLocal trusted developer ZIP packages only (unsigned).'))
        for title,fn in [('Update from ZIP',self.update_zip),('Rollback update',self.restore)]:
            b=QPushButton(title); b.clicked.connect(fn); layout.addWidget(b)
        layout.addStretch()
    def ready(self):
        if self.window.process is not None or any(x.dirty for x in (self.window.editor,self.window.broadcast,self.window.zones,self.window.general)):
            QMessageBox.warning(self,'Not ready','Finish radio operations and save or discard edits first.'); return False
        return True
    def update_zip(self):
        if not self.ready(): return
        path,_=QFileDialog.getOpenFileName(self,'Select trusted update ZIP','','ZIP (*.zip)')
        if not path: return
        try:
            m,payload=inspect(path,VERSION)
            if QMessageBox.question(self,'Approve unsigned local update',f"Target: {m.get('to_version')}\nOnly install code from a trusted source.\n"+'\n'.join(payload)+'\nInstall and close CHOMP?')!=QMessageBox.StandardButton.Yes: return
            backup=install(ROOT,payload); self.finish('Update installed. Rollback: '+str(backup))
        except Exception as e: QMessageBox.warning(self,'Update failed',str(e))
    def restore(self):
        if not self.ready(): return
        from pathlib import Path
        p=QFileDialog.getExistingDirectory(self,'Select rollback directory',str(ROOT/'.chomp-updates'))
        if not p: return
        if QMessageBox.question(self,'Rollback','Restore selected version and close?')!=QMessageBox.StandardButton.Yes: return
        try: rollback(ROOT,Path(p)); self.finish('Rollback complete.')
        except Exception as e: QMessageBox.warning(self,'Rollback failed',str(e))
    def finish(self,message):
        self.window.setEnabled(False)
        QMessageBox.information(None,'Restart required',message+'\nLaunch CHOMP again manually.')
        QApplication.quit()
