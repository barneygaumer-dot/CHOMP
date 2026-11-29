"""Offline, snapshot-relative candidate preparation. No serial access."""
import hashlib, json, re
from pathlib import Path
from datetime import datetime, timezone
from .settings_encoder import FIELDS

def sha(data): return hashlib.sha256(data).hexdigest()
def require(ok, message):
    if not ok: raise ValueError(message)
REGIONS = [('configuration',4096),('channels',49152),('zones',131072),('fm',4096)]
def snapshot(root, name):
    require(re.fullmatch(r'20\d{6}T\d{6}_\d{6}Z',name) is not None,'Invalid snapshot name')
    p=root/'backups'/name
    parts=[]
    for region,size in REGIONS:
        data=(p/(region+'.bin')).read_bytes(); require(len(data)==size,'Invalid region size'); parts.append(data)
    image=b''.join(parts); require(image==(p/'radio_config.bin').read_bytes(),'Combined image mismatch')
    sums=(p/'SHA256SUMS').read_text().splitlines()
    expected={n+'.bin':sha(b) for (n,_),b in zip(REGIONS,parts)}; expected['radio_config.bin']=sha(image)
    parsed={}
    for line in sums:
        h,n=line.split(); require(n not in parsed,'Duplicate manifest entry'); parsed[n]=h
    require(parsed==expected,'Checksum manifest mismatch')
    return image

def build(original, plan):
    require(len(original)==188416,'Invalid image size')
    require(type(plan) is dict and set(plan)<= {'settings','broadcast_names','broadcast','channels','zones'},'Unsupported plan')
    target=bytearray(original)
    for name,value in plan.get('settings',{}).items():
        require(name in FIELDS,'Unknown setting'); offset,limit=FIELDS[name]
        require(type(value) is int and 0<=value<=limit,'Invalid setting'); target[offset]=value
    for key,name in plan.get('broadcast_names',{}).items():
        require(type(key) is str and key.isdecimal() and str(int(key))==key and 1<=int(key)<=128,'Invalid preset')
        offset=184320+(int(key)-1)*32
        require(original[offset+9]==1,'Preset not active')
        require(type(name) is str and name and not any(ord(c)<32 for c in name),'Invalid name')
        encoded=name.encode('gbk'); require(len(encoded)<=16,'Name exceeds 16 bytes')
        target[offset+16:offset+32]=encoded.ljust(16,b'\xff')
    from .broadcast_encoder import patch_preset
    require(not (plan.get('broadcast') and plan.get('broadcast_names')), 'Mixed broadcast intents')
    for key, changes in plan.get('broadcast', {}).items():
        require(type(key) is str and key.isascii() and key.isdecimal() and str(int(key))==key and 1<=int(key)<=128,'Invalid preset')
        target[184320:] = patch_preset(bytes(target[184320:]), int(key), changes)
    from .channel_patch import patch_channels
    if 'channels' in plan:
        target[4096:53248] = patch_channels(original[4096:53248], plan['channels'])
    if 'zones' in plan:
        from .zone_encoder import patch_zone, decode_database
        active = {i+1 for i in range(1024) if target[4096+i*48+2]==1}
        zones = bytes(target[53248:184320])
        require(type(plan['zones']) is dict, 'Invalid zone intent')
        for key, changes in plan['zones'].items():
            require(type(key) is str and re.fullmatch(r'[1-9][0-9]{0,2}',key) and int(key)<=256,'Zone index')
            require(type(changes) is dict and changes and set(changes)<= {'name','members'},'Zone fields')
            if 'name' in changes: require(type(changes['name']) is str and all(ord(c)>=32 for c in changes['name']),'Zone name')
            if 'members' in changes: require(type(changes['members']) is list,'Zone members')
            zones = patch_zone(zones,int(key),active_channels=active,**changes)
        require(all(set(z['members'])<=active for z in decode_database(zones)), 'Inactive zone reference')
        target[53248:184320]=zones
    require(target!=original,'No changes')
    return bytes(target)

def prepare(root,name,plan):
    original=snapshot(root,name); target=build(original,plan)
    differences=[{'offset':i,'before':a,'after':b} for i,(a,b) in enumerate(zip(original,target)) if a!=b]
    report={'type':'CHOMP-NEXT-IMAGE-PREVIEW','source_snapshot':name,'source_sha256':sha(original),'candidate_sha256':sha(target),'intent':plan,'differences':differences,'modified_bytes':len(differences),'radio_write_authorized':False}
    return target,report

def publish(root,name,plan):
    target,report=prepare(root,name,plan)
    d=root/'candidates'/('NEXT_'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S_%fZ')); d.mkdir(mode=0o700)
    for filename,data in [('radio_config.bin',target),('verification.json',json.dumps(report,indent=2).encode())]:
        p=d/filename
        with p.open('xb') as f: f.write(data)
        p.chmod(0o400)
    return d,report
