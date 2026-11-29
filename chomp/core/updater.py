"""Trusted local developer updates; no archive scripts are executed."""
import hashlib, json, zipfile, tempfile, shutil, os, stat
from pathlib import Path, PurePosixPath
from datetime import datetime, timezone

def digest(data): return hashlib.sha256(data).hexdigest()
def check_path(name):
    p=PurePosixPath(name)
    if str(p)!=name or p.is_absolute() or '..' in p.parts or '\\' in name or len(p.parts)<2 or p.parts[0] not in ('chomp','src') or p.suffix!='.py':
        raise ValueError('Disallowed update path: '+name)
    return p

def inspect(package, version):
    with zipfile.ZipFile(package) as z:
        infos=z.infolist(); names=[i.filename for i in infos]
        if len(names)!=len(set(names)) or len(names)>200 or sum(i.file_size for i in infos)>16*1024*1024: raise ValueError('Invalid archive limits or duplicate names')
        for i in infos:
            if i.is_dir() or stat.S_IFMT(i.external_attr>>16) not in (0,stat.S_IFREG): raise ValueError('Nonregular archive entry')
        m=json.loads(z.read('update.json'))
        if m.get('format')!='CHOMP-UPDATE-1' or m.get('from_version')!=version or m.get('radio_write_authorized') is not False: raise ValueError('Incompatible package')
        files=m['files']; payload={}
        if not files or set(names)!=set(files)|{'update.json'}: raise ValueError('Manifest inventory mismatch')
        for name,h in files.items():
            check_path(name); data=z.read(name)
            if digest(data)!=h: raise ValueError('Hash mismatch: '+name)
            compile(data,name,'exec'); payload[name]=data
        return m,payload

def target(root,name):
    p=root
    for part in check_path(name).parts:
        p=p/part
        if p.is_symlink(): raise ValueError('Symlink destination: '+name)
    if p.exists() and not p.is_file(): raise ValueError('Nonregular destination')
    return p

def atomic(path,data):
    path.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as f: f.write(data); f.flush(); os.fsync(f.fileno())
        os.chmod(tmp,stat.S_IMODE(path.stat().st_mode) if path.exists() else 0o644); os.replace(tmp,path)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)

def install(root,payload):
    root=Path(root); paths={n:target(root,n) for n in payload}
    base=root/'.chomp-updates'
    if base.is_symlink(): raise ValueError('Symlink rollback directory')
    base.mkdir(exist_ok=True); backup=Path(tempfile.mkdtemp(prefix='rollback-',dir=base))
    old={n:p.read_bytes() if p.exists() else None for n,p in paths.items()}
    for n,data in old.items():
        if data is not None: atomic(backup/n,data)
    atomic(backup/'inventory.json',json.dumps({n:{'old':digest(old[n]) if old[n] is not None else None,'new':digest(v)} for n,v in payload.items()}).encode())
    changed=[]
    try:
        for n,data in payload.items():
            atomic(paths[n],data); changed.append(n)
    except Exception:
        for n in reversed(changed):
            if old[n] is None: paths[n].unlink()
            else: atomic(paths[n],old[n])
        raise
    return backup

def rollback(root,backup):
    root=Path(root); backup=Path(backup)
    if backup.parent!=root/'.chomp-updates' or backup.is_symlink(): raise ValueError('Invalid rollback location')
    inv=json.loads((backup/'inventory.json').read_text()); old={}; current={}
    for n,h in inv.items():
        p=target(root,n); current[n]=p.read_bytes()
        if digest(current[n])!=h['new']: raise ValueError('Installed file changed: '+n)
        old[n]=None if h['old'] is None else (backup/n).read_bytes()
        if old[n] is not None and digest(old[n])!=h['old']: raise ValueError('Rollback hash mismatch')
    changed=[]
    try:
        for n,data in old.items():
            p=target(root,n)
            if data is None: p.unlink()
            else: atomic(p,data)
            changed.append(n)
    except Exception:
        for n in changed: atomic(target(root,n),current[n])
        raise
