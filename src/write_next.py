"""Reusable settings/name writer with automatic independent readback."""
import argparse,json,os,time,uuid,subprocess,sys,re
from collections import Counter
from pathlib import Path
from verify_next import baseline,verify,sha,check
import write_radio as w

def load(root,d):
    d=Path(d).resolve(); check(d.parent==(root/'candidates').resolve(),'Select candidate directory')
    r=json.loads((d/'verification.json').read_text()); a=baseline(root,r['source_snapshot']); b=(d/'radio_config.bin').read_bytes(); verify(a,b,r)
    return a,b,r

def resolved(root,d):
    raw=(d/'journal.json').read_bytes(); j=json.loads(raw); r=json.loads((d/'resolution.json').read_text()); b=baseline(root,r['snapshot']); c=(d/'candidate.bin').read_bytes()
    check(r['state']=='PHYSICAL_READBACK_VERIFIED' and r['journal_sha256']==sha(raw) and r['candidate_sha256']==sha(c)==j['candidate_sha256'] and b==c,'Resolution mismatch')
    check(Counter(j['blocks'].values())=={'ACKNOWLEDGED':184}, 'Incomplete ACKs')
    check((root/'backups'/r['snapshot']/'radio_config.bin').stat().st_mtime>(d/'journal.json').stat().st_mtime,'Stale resolution')

def require_latest(root, name):
    names=snapshot_names(root)
    check(bool(names) and name==max(names),'Stale candidate: read radio and rebuild from latest snapshot')
    baseline(root,name)

def recover_prewrite(root,d,j):
    check(j.get('state')=='ABORTED_BEFORE_WRITE' and j.get('mode')=='LIVE_DYNAMIC' and j.get('blocks')=={} and j.get('automatic_retry') is False and j.get('automatic_recovery') is False,'Invalid prewrite abort journal')
    error=j.get('error')
    check(error in ('Live baseline differs; no writes sent','Handshake rejected'),'Unreviewed prewrite abort')
    a=baseline(root,j['source_snapshot']); c=(d/'candidate.bin').read_bytes()
    check(len(c)==len(a)==188416 and sha(c)==j['candidate_sha256'],'Invalid prewrite evidence')
    names=snapshot_names(root); check(bool(names),'Fresh extraction required')
    stamp=(d/'journal.json').stat().st_mtime
    name=max(names); latest=baseline(root,name)
    check((root/'backups'/name/'radio_config.bin').stat().st_mtime>stamp,'Fresh extraction required after prewrite abort')
    if error=='Live baseline differs; no writes sent':
        before=(d/'prewrite.bin').read_bytes()
        check(len(before)==188416 and before!=a,'Invalid prewrite evidence')
        return
    # A rejected handshake can occur before or after the completed precheck.
    # Only accept the early-handshake case here; other cases remain locked.
    check(not (d/'prewrite.bin').exists() and 'prewrite_sha256' not in j,'Unexpected handshake prewrite evidence')
    # Historical matching readback remains valid after later successful writes.
    for name in sorted(names,reverse=True):
        if name<=j['source_snapshot']: continue
        p=root/'backups'/name/'radio_config.bin'
        if p.stat().st_mtime<=stamp: continue
        if baseline(root,name)==a: return
    check(False,'Matching fresh extraction required after handshake abort')

def gate(root):
    t=root/'transactions'; legacy=t/'contrast-trial.lock'
    check(not (t/'dynamic-write.lock').exists(),'Active or interrupted write lock')
    check(not legacy.exists(), 'Legacy trial lock requires manual review; programming blocked')
    for d in t.iterdir() if t.exists() else []:
        if d.is_dir():
            j=json.loads((d/'journal.json').read_text())
            if j.get('state')=='ABORTED_BEFORE_WRITE': recover_prewrite(root,d,j)
            else: resolved(root,d)
    check(not (t/'dynamic-write.lock').exists(),'Active or interrupted write lock')

def snapshot_names(root):
    return {d.name for d in (root/'backups').iterdir() if d.is_dir() and re.fullmatch(r'20\d{6}T\d{6}_\d{6}Z',d.name)}

def automatic_readback(root,tx):
    before=snapshot_names(root)
    for attempt in range(1,4):
        print(f'[PHASE] Waiting for reboot / readback attempt {attempt}/3',flush=True)
        time.sleep(3)
        print('[PHASE] Physical readback',flush=True)
        try:
            result=subprocess.run([sys.executable,'-u',str(root/'src/extraction.py')],cwd=root,timeout=90)
        except subprocess.TimeoutExpired:
            print('[WARN] Readback timed out; manual verification required',flush=True); return False
        fresh=snapshot_names(root)-before
        if result.returncode==0 and len(fresh)==1:
            reconcile(root,tx,next(iter(fresh)))
            print('[VERIFIED] Physical readback exact match',flush=True); return True
        if fresh or result.returncode==0:
            print('[WARN] Ambiguous readback; manual verification required',flush=True); return False
    return False

def run(root,d,approval):
    print('[PHASE] Validating candidate and authorization',flush=True)
    a,b,r=load(root,d); check(sha(b)==approval,'Approval mismatch')
    print('[PHASE] Checking transaction interlocks',flush=True); gate(root)
    require_latest(root,r['source_snapshot'])
    os.umask(0o077); t=root/'transactions'; t.mkdir(exist_ok=True); lock=t/'dynamic-write.lock'
    with lock.open('x') as f: f.write(approval); f.flush(); os.fsync(f.fileno())
    tx=t/uuid.uuid4().hex; tx.mkdir(); j={'mode':'LIVE_DYNAMIC','state':'PREFLIGHT','candidate_sha256':sha(b),'source_snapshot':r['source_snapshot'],'blocks':{},'automatic_retry':False,'automatic_recovery':False}; commit=lambda:w.journal(tx/'journal.json',j)
    commit(); print('Transaction:',tx,flush=True)
    try:
        w.save(tx/'candidate.bin',b)
        print('[PHASE] Opening radio connection',flush=True)
        with w.serial.Serial(w.PORT,115200,timeout=.2,write_timeout=2,exclusive=True,rtscts=False,dsrdtr=False,xonxoff=False) as port:
            port.dtr=True; port.rts=False; time.sleep(.2)
            print('[PHASE] Reading live baseline',flush=True); before=w.read_all(port)
            print('[PHASE] Comparing live baseline',flush=True); w.save(tx/'prewrite.bin',before); check(before==a,'Live baseline differs; no writes sent')
            j['prewrite_sha256']=sha(before); j['state']='PROGRAMMING'; commit()
            print('[PHASE] Programming radio',flush=True); w.program(port,a,b,j,commit)
        j['state']='READBACK_PENDING'; commit()
        try:
            if automatic_readback(root,tx.name): return 0
        except Exception as e:
            print('[WARN] Readback verification:',e,flush=True)
        print('[PENDING] Read Radio after session exit',flush=True); return 2
    except BaseException as e:
        j['state']=w.failure_state(j['blocks']); j['error']=str(e); commit(); print('[FAIL]',e,flush=True); return 3 if j['state']=='ABORTED_BEFORE_WRITE' else 1
    finally: lock.unlink()

def reconcile(root,tx,name):
    d=root/'transactions'/tx; check(d.resolve().parent==(root/'transactions').resolve(),'Invalid transaction'); raw=(d/'journal.json').read_bytes(); j=json.loads(raw); b=baseline(root,name); c=(d/'candidate.bin').read_bytes(); check(b==c and sha(c)==j['candidate_sha256'],'Physical mismatch'); check(Counter(j['blocks'].values())=={'ACKNOWLEDGED':184},'Incomplete ACKs'); check((root/'backups'/name/'radio_config.bin').stat().st_mtime>(d/'journal.json').stat().st_mtime,'Stale readback'); r={'state':'PHYSICAL_READBACK_VERIFIED','snapshot':name,'candidate_sha256':sha(c),'journal_sha256':sha(raw),'radio_write_authorized':False}; p=d/'resolution.json'
    if p.exists(): check(json.loads(p.read_text())==r,'Resolution differs')
    else: w.save(p,json.dumps(r,indent=2).encode())
    print(json.dumps(r,indent=2))

if __name__=='__main__':
    import sys
    p=argparse.ArgumentParser(); p.add_argument('candidate',nargs='?'); p.add_argument('--approve-sha256'); p.add_argument('--reconcile',nargs=2); p.add_argument('--check-gate',action='store_true'); args=p.parse_args()
    if args.check_gate:
        try: gate(w.ROOT)
        except Exception as e: print('[LOCKED]',e,flush=True); sys.exit(1)
    elif args.reconcile: reconcile(w.ROOT,*args.reconcile)
    else: sys.exit(run(w.ROOT,args.candidate,args.approve_sha256))
