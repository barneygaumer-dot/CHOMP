import argparse,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]; sys.path.insert(0,str(ROOT))
from chomp.core.next_image import publish
p=argparse.ArgumentParser(); p.add_argument('snapshot'); p.add_argument('--contrast',type=int); p.add_argument('--station',nargs=2,metavar=('PRESET','NAME')); a=p.parse_args()
plan={'settings':{},'broadcast_names':{}}
if a.contrast is not None: plan['settings']['contrast']=a.contrast
if a.station: plan['broadcast_names'][a.station[0]]=a.station[1]
d,r=publish(ROOT,a.snapshot,plan); print(json.dumps(r,indent=2)); print('Candidate:',d); print('OFFLINE ONLY — radio writes locked')
