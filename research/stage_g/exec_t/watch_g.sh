# watch_g.sh <step> <config...>: waits for the VM to end, mirrors its objects with MD5 check, records VM times, deletes the VM
G=gcloud; command -v gcloud.cmd >/dev/null && G=gcloud.cmd; P=--project=scholarlens-dev; S=$1; shift
X=gs://scholarlens-dev-research-sl26/research-runs/GCP_RESEARCH_RP1/STAGEC-G-T900-V1-20261224; read -r VM Z < <(tr -d '\r' < vm_$S.txt)
while true; do
 st=$("$G" compute instances describe $VM $P --zone=$Z --format="value(status)" 2>/dev/null | tr -d '\r'); L=$("$G" storage ls "$X/$S/vm/orchestrator*" 2>/dev/null)
 { [ -n "$L" ] && [ "$st" != RUNNING ] && [ "$st" != STOPPING ]; } || [ -z "$st" ] || [ "$st" = TERMINATED ] && break; sleep 15
done
echo "END [$st] ${L##*/}"; "$G" compute instances describe $VM $P --zone=$Z --format=json > vm_final_$S.json 2>/dev/null
"$G" compute instances delete $VM $P --zone=$Z --quiet >/dev/null 2>&1
mkdir -p raw/vm_$S; for a in "$@"; do mkdir -p raw/$a; "$G" storage cp -r "$X/$a/*" raw/$a/ >/dev/null 2>&1; done; "$G" storage cp -r "$X/$S/*" raw/vm_$S/ >/dev/null 2>&1
{ for a in $S "$@"; do "$G" storage objects list "$X/$a/**" --format=json; echo ,; done; } > remote_objects_$S.txt
python - $S <<'E2'
import json,sys,base64,hashlib,tarfile,glob
from pathlib import Path
from datetime import datetime as D
s=sys.argv[1];o=[x for l in json.loads('['+Path(f'remote_objects_{s}.txt').read_text('utf8').rstrip().rstrip(',')+']') for x in l];bad=0
for x in o:
    r=x['name'].split('20261224/')[1];p=Path('raw')/(('vm_'+r) if r.startswith(s+'/') else r);bad+=not p.exists() or base64.b64encode(hashlib.md5(p.read_bytes()).digest()).decode()!=(x.get('md5_hash') or x.get('md5Hash'))
Path(f'remote_objects_{s}.json').write_text(json.dumps(o));Path(f'remote_objects_{s}.txt').unlink();print(len(o),'objects, mismatches',bad)
for t in glob.glob(f'raw/vm_{s}/vm/runs.*.tgz'):
    with tarfile.open(t) as z: z.extractall(f'raw/vm_{s}',members=[m for m in z.getmembers() if 'staging' in m.name],filter='data')
v=json.load(open(f'vm_final_{s}.json'));t=(D.fromisoformat(v['lastStopTimestamp'])-D.fromisoformat(v['creationTimestamp'])).total_seconds() if v.get('lastStopTimestamp') else None;print('billable seconds',t,'list USD',t and round(t/3600*(.65291352+150*.11/730),4))
E2
