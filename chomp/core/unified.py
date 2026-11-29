"""Collect exact regional workspaces into one offline candidate."""
from .next_image import build, require
from .serializer import serialize_database
from .broadcast_encoder import decode_record
from .zone_encoder import decode_database

FIELDS=('name','band_index','mode_index','frequency_hz','step_index','bandwidth_index','attenuation_index','bfo')

def collect(original, settings, channel_original, channel_working, zones, fm):
    require(len(original)==188416 and len(zones)==131072 and len(fm)==4096,'Workspace size mismatch')
    plan={}
    if settings: plan['settings']=dict(settings)
    expected, changes=serialize_database(original[4096:53248],channel_original,channel_working)
    if changes:
        plan['channels']={}
        for c in changes: plan['channels'].setdefault(str(c['channel']),{})[c['field']]=c['new_value']
    zi={}
    for a,b in zip(decode_database(original[53248:184320]),decode_database(zones)):
        delta={k:b[k] for k in ('name','members') if a[k]!=b[k]}
        if delta: zi[str(a['zone'])]=delta
    if zi: plan['zones']=zi
    bi={}
    for i in range(128):
        a=original[184320+i*32:184320+(i+1)*32]; b=fm[i*32:(i+1)*32]
        if a==b: continue
        old,new=decode_record(a,i+1),decode_record(b,i+1)
        delta={'active':False} if not new['active'] else {k:new[k] for k in FIELDS if not old['active'] or old[k]!=new[k]}
        if 'band_index' in delta: delta['frequency_hz']=new['frequency_hz']
        bi[str(i+1)]=delta
    if bi: plan['broadcast']=bi
    candidate=build(original,plan)
    require(candidate[4096:53248]==expected and candidate[53248:184320]==zones and candidate[184320:]==fm,'Candidate does not exactly match all workspaces')
    return plan,candidate
