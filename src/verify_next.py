"""Independent offline verifier; never imports candidate builder or serial transport."""
import hashlib,json,re,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def sha(b): return hashlib.sha256(b).hexdigest()
def check(ok,msg):
    if not ok: raise ValueError(msg)
def baseline(root,name):
    check(isinstance(name,str) and re.fullmatch(r'20\d{6}T\d{6}_\d{6}Z',name),'Invalid snapshot')
    p=root/'backups'/name
    pieces={}
    for n,s in [('configuration',4096),('channels',49152),('zones',131072),('fm',4096)]:
        b=(p/(n+'.bin')).read_bytes(); check(len(b)==s,'Region size'); pieces[n+'.bin']=b
    b=b''.join(pieces.values()); check(b==(p/'radio_config.bin').read_bytes(),'Combined mismatch'); pieces['radio_config.bin']=b
    rows=[line.split() for line in (p/'SHA256SUMS').read_text().splitlines()]
    check(len(rows)==5 and all(len(r)==2 for r in rows),'Manifest format')
    check({n:h for h,n in rows}=={n:sha(v) for n,v in pieces.items()},'Manifest mismatch')
    return b

def verify(original,actual,r):
    check(len(original)==len(actual)==188416,'Image size')
    check(r.get('type')=='CHOMP-NEXT-IMAGE-PREVIEW' and r.get('radio_write_authorized') is False,'Report type or authorization')
    check(r.get('source_sha256')==sha(original) and r.get('candidate_sha256')==sha(actual),'Hash mismatch')
    plan=r['intent']; check(type(plan) is dict and set(plan)<= {'settings','broadcast_names','broadcast','channels','zones'},'Unknown intent')
    allowed={}; fields={'contrast':(220,30),'squelch':(223,10),'tx_mic':(226,31),'rx_speaker':(227,63),'rx_dac':(228,15),'brightness':(237,6)}
    for group in plan.values(): check(type(group) is dict,'Invalid intent group')
    for n,v in plan.get('settings',{}).items():
        check(n in fields,'Unknown setting'); i,m=fields[n]; check(type(v) is int and 0<=v<=m,'Setting range'); allowed[i]=v
    for k,n in plan.get('broadcast_names',{}).items():
        check(type(k) is str and re.fullmatch(r'[1-9][0-9]{0,2}',k) and int(k)<=128,'Preset index')
        i=184320+(int(k)-1)*32; check(original[i+9]==1,'Inactive preset')
        check(type(n) is str and n and all(ord(c)>=32 for c in n),'Invalid name'); b=n.encode('gbk'); check(len(b)<=16,'Name length')
        allowed.update({i+16+j:v for j,v in enumerate(b.ljust(16,b'\xff'))})
    check(not (plan.get('broadcast') and plan.get('broadcast_names')), 'Mixed broadcast intents')
    for key, changes in plan.get('broadcast', {}).items():
        check(type(key) is str and re.fullmatch(r'[1-9][0-9]{0,2}',key) and int(key)<=128,'Preset index')
        i=184320+(int(key)-1)*32
        old=original[i:i+32]; record=bytearray(old)
        fields={'band_index':(0,3),'mode_index':(1,4),'step_index':(2,7),'bandwidth_index':(3,5),'attenuation_index':(4,38)}
        names=set(fields)|{'bfo','frequency_hz','name'}
        check(type(changes) is dict and bool(changes) and set(changes)<=names|{'active'},'Broadcast fields')
        check('active' not in changes or type(changes['active']) is bool,'Active type')
        if changes.get('active') is False:
            check(set(changes)=={'active'} and old[9]==1,'Invalid deletion')
            record[:]=b'\xff'*32
        else:
            check(old[9]==1 or (old==b'\xff'*32 and names<=set(changes)), 'Invalid new preset')
            for field,(offset,limit) in fields.items():
                if field in changes:
                    v=changes[field]; check(type(v) is int and 0<=v<=limit,'Broadcast enum'); record[offset]=v
                check(record[offset]<=limit,'Invalid resulting enum')
            band=record[0]; check((record[1]==0)==(band==0),'Band/mode mismatch')
            check(band==old[0] or 'frequency_hz' in changes,'Band change requires frequency')
            low,high,scale=((64000000,108000000,10000),(2000000,30000000,1000),(520000,1710000,1000),(153000,279000,1000))[band]
            if 'frequency_hz' in changes:
                v=changes['frequency_hz']; check(type(v) is int and low<=v<=high and v%scale==0,'Frequency range or alignment'); record[7:9]=(v//scale).to_bytes(2,'little')
            check(low<=int.from_bytes(record[7:9],'little')*scale<=high,'Resulting frequency')
            if 'bfo' in changes:
                v=changes['bfo']; check(type(v) is int and -32767<=v<=32767,'BFO range'); record[5:7]=(v+32768).to_bytes(2,'little')
            check(int.from_bytes(record[5:7],'little')!=0,'Invalid resulting BFO')
            if 'name' in changes:
                v=changes['name']; check(type(v) is str and all(ord(c)>=32 for c in v),'Name'); b=v.encode('gbk'); check(len(b)<=16,'Name length'); record[16:32]=b.ljust(16,b'\xff')
            record[9]=1
        allowed.update({i+j:v for j,v in enumerate(record)})
    from decimal import Decimal
    for key, changes in plan.get('channels',{}).items():
        check(type(key) is str and re.fullmatch(r'[1-9][0-9]{0,3}',key) and int(key)<=1024,'Channel index')
        i=4096+(int(key)-1)*48
        check(original[i:i+48]!=b'\xff'*48,'Empty channel')
        mapping={'rx_tone':(4,2),'rx_mhz':(6,4),'tx_mhz':(10,4),'tx_tone':(14,2),'name':(32,16),'power':(16,1),'bandwidth':(3,1),'scan':(19,1)}
        check(type(changes) is dict and changes and set(changes)<=mapping.keys(),'Channel fields')
        for field,v in changes.items():
            check(type(v) is str,'Channel value type')
            offset,size=mapping[field]
            raw=actual[i+offset:i+offset+size]
            if field in ('power','bandwidth','scan'):
                options={'power':{'Low':0,'High':1},'bandwidth':{'Wide':0,'Narrow':1},'scan':{'Add':0,'Remove':128}}[field]
                check(v in options,'Channel enum')
                old=original[i+offset]
                check(field=='scan' or old in (0,1),'Baseline enum')
                expected=options[v] | ((old&127) if field=='scan' else 0)
                check(raw==bytes([expected]),'Channel enum mismatch or protected bits changed')
            elif field=='name':
                check(all(ord(c)>=32 for c in v) and len(v.encode('gbk'))<=16,'Channel name')
                check(raw.rstrip(b'\xff').decode('gbk')==v,'Channel name mismatch')
            elif field.endswith('_mhz'):
                check(re.fullmatch(r'[0-9]{1,5}(?:\.[0-9]{1,6})?',v),'Frequency syntax')
                n=int.from_bytes(raw,'little'); check(n>0 and Decimal(v)==Decimal(n)/100000,'Frequency mismatch')
            else:
                n=int.from_bytes(raw,'little'); mode=n>>12; val=n&4095
                decoded='Off' if n==0 else (f'{Decimal(val)/10:.1f} Hz' if mode==1 and val else (f'D{val:03o}N' if mode==2 and val<=511 else None))
                check(decoded is not None and v==decoded,'Tone mismatch')
            allowed.update({i+offset+j:x for j,x in enumerate(raw)})
    if 'zones' in plan:
        active={i+1 for i in range(1024) if original[4096+i*48+2]==1}
        for key, changes in plan['zones'].items():
            check(type(key) is str and re.fullmatch(r'[1-9][0-9]{0,2}',key) and int(key)<=256,'Zone index')
            check(type(changes) is dict and changes and set(changes)<= {'name','members'},'Zone fields')
            i=53248+(int(key)-1)*512
            if 'name' in changes:
                n=changes['name']; check(type(n) is str and n.strip() and all(ord(c)>=32 for c in n),'Zone name')
                b=n.encode('gbk'); check(len(b)<=16,'Zone name length')
                allowed.update({i+4+j:v for j,v in enumerate(b.ljust(16,b'\xff'))})
            if 'members' in changes:
                m=changes['members']; check(type(m) is list and len(m)<=200 and all(type(v) is int and v in active for v in m),'Zone members')
                check(len(set(m))==len(m),'Duplicate zone member')
                allowed[i]=allowed[i+1]=len(m)
                b=b''.join((v-1).to_bytes(2,'little') for v in m)+b'\xff\xff'*(200-len(m))
                allowed.update({i+20+j:v for j,v in enumerate(b)})
        for image in (original,actual):
            for z in range(256):
                i=53248+z*512; count=image[i]
                check(count==image[i+1] and count<=200,'Zone count')
                refs=[int.from_bytes(image[j:j+2],'little') for j in range(i+20,i+420,2)]
                check(all(v+1 in active for v in refs[:count]) and len(set(refs[:count]))==count and all(v==65535 for v in refs[count:]),'Invalid zone references')
    diffs=[]
    for i,(a,b) in enumerate(zip(original,actual)):
        check(b==allowed.get(i,a),f'Unexpected byte at {i:#x}')
        if a!=b: diffs.append({'offset':i,'before':a,'after':b})
    check(bool(diffs) and r.get('differences')==diffs and r.get('modified_bytes')==len(diffs),'Difference report mismatch')
    return {'verified':True,'candidate_sha256':sha(actual),'modified_bytes':len(diffs),'preserved_bytes':len(actual)-len(diffs),'radio_write_authorized':False}
def main():
    d=Path(sys.argv[1]); r=json.loads((d/'verification.json').read_text()); a=baseline(ROOT,r['source_snapshot']); print(json.dumps(verify(a,(d/'radio_config.bin').read_bytes(),r),indent=2))
if __name__=='__main__': main()
