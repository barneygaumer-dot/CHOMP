"""Existing-channel edits only; no transport dependency."""
import re
from decimal import Decimal
FIELDS={'rx_tone':(4,2),'rx_mhz':(6,4),'tx_mhz':(10,4),'tx_tone':(14,2),'name':(32,16),'power':(16,1),'bandwidth':(3,1),'scan':(19,1)}
def encode(field,v):
    if type(v) is not str: raise ValueError('Field must be text')
    if field=='name':
        b=v.encode('gbk')
        if len(b)>16 or any(ord(c)<32 for c in v): raise ValueError('Invalid name')
        return b.ljust(16,b'\xff')
    if field.endswith('_mhz'):
        if not re.fullmatch(r'[0-9]{1,5}(?:\.[0-9]{1,6})?',v): raise ValueError('Invalid frequency')
        n=Decimal(v)*100000
        if not 0<n<=0xffffffff or n!=int(n): raise ValueError('Frequency range/alignment')
        return int(n).to_bytes(4,'little')
    if v=='Off': n=0
    elif re.fullmatch(r'[0-9]{1,3}\.[0-9] Hz',v):
        n=int(Decimal(v[:-3])*10)
        if not 1<=n<=4095: raise ValueError('Tone range')
        n|=4096
    elif re.fullmatch(r'D[0-7]{3}N',v): n=8192|int(v[1:4],8)
    else: raise ValueError('Unsupported tone')
    return n.to_bytes(2,'little')
def patch_channels(data,plan):
    if len(data)!=49152 or type(plan) is not dict or not plan: raise ValueError('Invalid channel plan')
    out=bytearray(data)
    for key,changes in plan.items():
        if type(key) is not str or not re.fullmatch(r'[1-9][0-9]{0,3}',key) or int(key)>1024: raise ValueError('Channel index')
        i=(int(key)-1)*48
        if data[i:i+48]==b'\xff'*48: raise ValueError('Empty channel')
        if type(changes) is not dict or not changes or not set(changes)<=FIELDS.keys(): raise ValueError('Unsupported channel fields')
        for field,v in changes.items():
            start,size=FIELDS[field]
            if field in ('power','bandwidth','scan'):
                options={'power':('Low','High'),'bandwidth':('Wide','Narrow'),'scan':('Add','Remove')}[field]
                if v not in options: raise ValueError('Invalid channel enum')
                if field=='scan': out[i+start]=(out[i+start]&127)|(options.index(v)<<7)
                else:
                    if out[i+start] not in (0,1): raise ValueError('Invalid baseline enum')
                    out[i+start]=options.index(v)
            else: out[i+start:i+start+size]=encode(field,v)
    return bytes(out)
