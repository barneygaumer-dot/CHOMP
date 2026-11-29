"""Simulation only. No serial device access or transport injection."""
import hashlib,json,os,tempfile
from pathlib import Path
START=bytes.fromhex("345205109b")
END=bytes.fromhex("345205ee79")
ACK=b"\x06"
SIZE=188416
MAP=[(op,i,base+i) for op,n,base in ((144,4,8),(145,48,16),(146,128,112),(153,4,856)) for i in range(n)]
def digest(b): return hashlib.sha256(b).hexdigest()
def frame(op,index,payload=b""):
    body=bytes([op])+index.to_bytes(2,"big")+payload
    return body+bytes([sum(body)&255])
def check(ok,msg):
    if not ok: raise ValueError(msg)
class VirtualRadio:
    def __init__(self,original):
        self.memory=bytearray(original); self.phase="idle"; self.cursor=0
    def exchange(self,p):
        if p==START and self.phase=="idle":
            self.phase="probe"; self.cursor=0; return ACK
        if p==END and ((self.phase=="write" and self.cursor==184) or (self.phase=="read" and self.cursor==184)):
            self.phase="idle"; return b""
        check(len(p) in (4,1028) and sum(p[:-1])%256==p[-1],"Malformed packet")
        index=p[1]*256+p[2]
        if self.phase=="probe" and p[0]==82 and len(p)==4 and index==0:
            self.phase="password"; body=p[:3]+bytes(1024)
            return body+bytes([sum(body)%256])
        if self.phase=="password" and p[0]==82 and len(p)==4 and index==8:
            self.phase="write"; body=p[:3]+self.memory[:1024]
            return body+bytes([sum(body)%256])
        if self.phase=="probe" and p[0]==82 and len(p)==4 and index==8:
            self.phase="read"
        if self.phase=="write":
            check(self.cursor<184 and len(p)==1028,"Unexpected write")
            # Independent region boundary calculation.
            k=self.cursor
            if k<4: op,i=144,k
            elif k<52: op,i=145,k-4
            elif k<180: op,i=146,k-52
            else: op,i=153,k-180
            check((p[0],index)==(op,i),"Wrong block order")
            self.memory[k*1024:(k+1)*1024]=p[3:-1]; self.cursor+=1
            return ACK
        if self.phase=="read":
            k=self.cursor
            check(k<184 and len(p)==4 and p[0]==82,"Unexpected read")
            addr=k+8 if k<4 else k+12 if k<52 else k+60 if k<180 else k+676
            check(index==addr,"Wrong read address")
            body=p[:3]+self.memory[k*1024:(k+1)*1024]; self.cursor+=1
            return body+bytes([sum(body)%256])
        raise ValueError("Unexpected session state")
def read_payload(response,address):
    check(len(response)==1028 and response[:3]==bytes([82])+address.to_bytes(2,"big") and sum(response[:-1])%256==response[-1],"Invalid read response")
    return response[3:-1]
def simulate(original,image,approval,directory,fault=None):
    check(len(original)==len(image)==SIZE,"Invalid image length")
    check(digest(image)==approval and original[:12]==image[:12],"Approval/password mismatch")
    directory=Path(directory); directory.mkdir(parents=True,exist_ok=False)
    radio=VirtualRadio(original)
    j={"mode":"WIRE_SIMULATION","state":"STARTED","image_sha256":approval,"hardware_validated":False,"radio_write_authorized":False,"automatic_retry":False,"automatic_recovery":False,"blocks":{f"0x{a:04X}":"NOT_ATTEMPTED" for _,_,a in MAP}}
    def save():
        fd,tmp=tempfile.mkstemp(dir=directory)
        with os.fdopen(fd,"w") as f: json.dump(j,f,indent=2); f.flush(); os.fsync(f.fileno())
        os.replace(tmp,directory/"journal.json")
    save()
    try:
        check(radio.exchange(START)==ACK,"Connect failed")
        read_payload(radio.exchange(frame(82,0)),0)
        check(read_payload(radio.exchange(frame(82,8)),8)==original[:1024],"Baseline probe mismatch")
        for k,(op,i,a) in enumerate(MAP):
            key=f"0x{a:04X}"; j["blocks"][key]="OUTCOME_UNKNOWN"; save()
            p=frame(op,i,image[k*1024:(k+1)*1024])
            if k==2 and fault=="checksum": p=p[:-1]+bytes([p[-1]^1])
            if k==2 and fault=="truncated": p=p[:-1]
            response=radio.exchange(p)
            if k==2 and fault=="timeout": response=b""
            if k==2 and fault=="nak": response=b"\x15"
            check(response==ACK,"Missing or unexpected ACK")
            j["blocks"][key]="ACKNOWLEDGED"; save()
        radio.exchange(END)
        if fault=="readback": radio.memory[100]^=1
        check(radio.exchange(START)==ACK,"Readback connection failed")
        result=[]
        for k,(_,_,a) in enumerate(MAP):
            b=read_payload(radio.exchange(frame(82,a)),a)
            check(b==image[k*1024:(k+1)*1024],"Readback mismatch")
            result.append(b); j["blocks"][f"0x{a:04X}"]="READBACK_VERIFIED"; save()
        radio.exchange(END)
        j["readback_sha256"]=digest(b"".join(result)); j["state"]="VERIFIED"
    except ValueError as e:
        j["state"]="ABORTED"; j["error"]=str(e)
    save(); return j
