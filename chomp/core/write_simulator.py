"""Simulation only. No serial transport, packet emission or hardware access."""
import hashlib, json, os, tempfile
from pathlib import Path
SIZE=188416
ADDRESSES=tuple(list(range(8,12))+list(range(16,64))+list(range(112,240))+list(range(856,860)))
def digest(data): return hashlib.sha256(data).hexdigest()
def simulate(original, image, approval, directory, *, live=None, fault=None):
    if len(original)!=SIZE or len(image)!=SIZE: raise ValueError('Invalid image size')
    if approval!=digest(image): raise ValueError('Approval fingerprint mismatch')
    if image[:12]!=original[:12]: raise ValueError('Protected password bytes changed')
    if live is not None and live!=original: raise ValueError('Simulated baseline drift')
    if fault is not None and (fault[0] not in ADDRESSES or fault[1] not in ('timeout','disconnect','nack','corrupt')): raise ValueError('Invalid fault')
    directory=Path(directory); directory.mkdir(parents=True,exist_ok=False)
    memory=bytearray(original)
    report={'mode':'SIMULATION','state':'RUNNING','image_sha256':digest(image),'blocks':{f'0x{a:04X}':'NOT_ATTEMPTED' for a in ADDRESSES},'automatic_retry':False,'automatic_recovery':False,'hardware_validated':False,'radio_write_authorized':False}
    def save():
        fd,path=tempfile.mkstemp(dir=directory)
        try:
            with os.fdopen(fd,'w') as f: json.dump(report,f,indent=2); f.flush(); os.fsync(f.fileno())
            os.replace(path,directory/'journal.json')
        finally:
            if os.path.exists(path): os.unlink(path)
    save()
    for i,a in enumerate(ADDRESSES):
        key=f'0x{a:04X}'; pos=i*1024
        report['blocks'][key]='OUTCOME_UNKNOWN'; save()
        kind=fault[1] if fault and fault[0]==a else None
        if kind!='nack': memory[pos:pos+1024]=image[pos:pos+1024]
        if kind in ('timeout','disconnect','nack'):
            report['state']='ABORTED'; report['fault']=kind; save(); return report
        if kind=='corrupt': memory[pos]^=1
        report['blocks'][key]='ACKNOWLEDGED'; save()
    for i,a in enumerate(ADDRESSES):
        pos=i*1024; key=f'0x{a:04X}'
        report['blocks'][key]='READBACK_VERIFIED' if memory[pos:pos+1024]==image[pos:pos+1024] else 'READBACK_MISMATCH'
    report['state']='VERIFIED' if memory==image else 'FAILED_READBACK'; report['readback_sha256']=digest(memory); save(); return report
