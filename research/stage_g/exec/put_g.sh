# put_g.sh <step> <file...>: create-only upload, MD5 check, generations to remote_<step>.json
G=gcloud; command -v gcloud.cmd >/dev/null && G=gcloud.cmd; B=gs://scholarlens-dev-research-sl26/research-runs/inputs; S=$1; shift
for f in "$@"; do "$G" storage cp --if-generation-match=0 "$f" "$B/$(basename $f)" >/dev/null 2>&1 || { echo "FAIL $f"; exit 1; }; done
"$G" storage objects list "$B/stagec-stage-g-*" --format=json > objs.json
python - $S "$@" <<'P'
import json,sys,base64,hashlib,os
o={x['name'].split('/')[-1]:x for x in json.load(open('objs.json'))};out={}
for p in sys.argv[2:]:
    n=os.path.basename(p);x=o[n];assert base64.b64encode(hashlib.md5(open(p,'rb').read()).digest()).decode()==(x.get('md5_hash') or x.get('md5Hash'));out[n]=int(x['generation'])
json.dump(out,open(f'remote_{sys.argv[1]}.json','w'),indent=1);print(out)
P
rm -f objs.json
