"""Shared radio transport; use write_next for verified programming."""
import hashlib, json, os, sys, time, uuid
from pathlib import Path
from datetime import datetime, timezone
from extraction import PORT, ROOT, REGIONS, CONNECT, END, ACK, read_exact, read_block
import serial

def sha(b): return hashlib.sha256(b).hexdigest()
def require(ok,msg):
    if not ok: raise RuntimeError(msg)
def frame(op,index,data):
    require(len(data)==1024,'Invalid block size')
    b=bytes([op])+index.to_bytes(2,'big')+data
    return b+bytes([sum(b)&255])
def save(path,data):
    with path.open('xb') as f:
        f.write(data); f.flush(); os.fsync(f.fileno())
    path.chmod(0o400)
def journal(path,j):
    tmp=path.with_suffix('.tmp')
    with tmp.open('w') as f:
        json.dump(j,f,indent=2); f.flush(); os.fsync(f.fileno())
    os.replace(tmp,path)
    fd=os.open(path.parent,os.O_DIRECTORY)
    try: os.fsync(fd)
    finally: os.close(fd)
def send(r,b):
    require(r.write(b)==len(b),'Short serial write'); r.flush()
def start(r):
    r.reset_input_buffer(); send(r,CONNECT); require(read_exact(r,1)==ACK,'Handshake rejected')
def end(r): send(r,END); time.sleep(.5)
def read_all(r):
    start(r)
    try:
        blocks = []
        for lo,hi in REGIONS.values():
            for a in range(lo,hi+1):
                blocks.append(read_block(r,a))
                print(f'[PRECHECK] {len(blocks)}/184', flush=True)
        return b''.join(blocks)
    finally: end(r)
def program(r,original,target,j,commit):
    start(r)
    read_block(r,0)
    require(read_block(r,8)==original[:1024],'Prewrite configuration changed')
    k=0
    for op,n in ((144,4),(145,48),(146,128),(153,4)):
        for idx in range(n):
            j['blocks'][str(k)]='OUTCOME_UNKNOWN'; commit()
            send(r,frame(op,idx,target[k*1024:(k+1)*1024]))
            require(read_exact(r,1,timeout=5)==ACK,f'Unexpected ACK at {op:02X}:{idx}')
            j['blocks'][str(k)]='ACKNOWLEDGED'; commit(); k+=1
            print(f'[ACK] {k}/184',flush=True)
    j['state']='ALL_BLOCKS_ACKNOWLEDGED'; commit()
    print('[PHASE] Terminating programming session',flush=True)
    end(r)
    j['state']='END_SENT'; commit()
def failure_state(blocks):
    if len(blocks)==184 and all(v=='ACKNOWLEDGED' for v in blocks.values()):
        return 'READBACK_PENDING'
    return 'OUTCOME_UNCERTAIN' if blocks else 'ABORTED_BEFORE_WRITE'

if __name__ == "__main__":
    raise SystemExit("Standalone trial retired; use verified candidate programming.")
