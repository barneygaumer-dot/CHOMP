"""Offline channel/zone reference checks for RT-860G."""
import struct

def validate(channels, zones):
    if len(channels)!=49152 or len(zones)!=131072:
        raise ValueError('Invalid dependency region size')
    active={i+1 for i in range(1024) if channels[i*48+2]==1}
    assigned=set()
    for i in range(256):
        r=zones[i*512:(i+1)*512]; n=r[0]
        refs=struct.unpack('<200H',r[20:420])
        if n!=r[1] or n>200 or any(x!=65535 for x in refs[n:]):
            raise ValueError(f'Zone {i+1}: invalid membership layout')
        members=[x+1 for x in refs[:n]]
        if len(set(members))!=n or not set(members)<=active:
            raise ValueError(f'Zone {i+1}: duplicate or inactive reference')
        assigned.update(members)
    return {'active_channels':len(active),'unassigned_channels':sorted(active-assigned)}
