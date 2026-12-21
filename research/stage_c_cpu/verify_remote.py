import json,hashlib,subprocess,urllib.request,urllib.parse,concurrent.futures
from pathlib import Path
root=Path("full/raw")
prefix="research-runs/GCP_RESEARCH_RP1/STAGEC-FULL-CPU-V3-20261221/"
url="https://storage.googleapis.com/storage/v1/b/scholarlens-dev-research-sl26/o"
h={"Authorization":"Bearer "+subprocess.check_output(["gcloud.cmd","auth","print-access-token","--quiet"],text=True).strip()}
def get(path):
 with urllib.request.urlopen(urllib.request.Request(url+path,headers=h),timeout=45) as r:return r.read()
listing=json.loads(get('?prefix='+prefix))
assert not listing.get('nextPageToken')
files={x.relative_to(root).as_posix():hashlib.sha256(x.read_bytes()).hexdigest() for x in root.rglob('*') if x.is_file()}
objects={x['name'][len(prefix):]:x['generation'] for x in listing['items'] if not x['name'].endswith('/')}
assert objects.keys()==files.keys(),(len(objects),len(files))
def check(k):
 data=get('/'+urllib.parse.quote(prefix+k,safe='')+'?alt=media&generation='+objects[k])
 assert hashlib.sha256(data).hexdigest()==files[k], k
with concurrent.futures.ThreadPoolExecutor(12) as pool:list(pool.map(check,objects))
Path("full/remote_generations.json").write_bytes(json.dumps(objects,sort_keys=True,indent=1).encode())
Path("full/SHA256SUMS_RAW.txt").write_bytes(''.join(f'{files[k]}  {k}\n' for k in sorted(files)).encode())
print('verified',len(files))
