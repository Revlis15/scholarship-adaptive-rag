"""Re-hashes every Stage A-G freeze manifest. verify_freezes.py <output.json>"""
import hashlib, json, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
G = Path(__file__).resolve().parents[1]; R = G.parent; A = (R/"../gcp_stage_a_20261209").resolve(); C = R/"stage_c/evaluation"; F = R/"stage_f"
M = [("Stage A", A/"SHA256SUMS.txt", A), ("Stage B", R/"SHA256SUMS_STAGE_B.txt", R), ("Preprocessing freeze", R/"preprocessing/SHA256SUMS_PP_PHASE1_FREEZE.txt", R/"preprocessing"), ("Preprocessing results", R/"preprocessing/SHA256SUMS_PP_PHASE1_RESULTS.txt", R/"preprocessing"), ("Stage C", C/"final_c/STAGE_C_RESEARCH_FREEZE.sha256", C),
     ("Stage D", R/"stage_d/STAGE_D_RESEARCH_FREEZE.sha256", R/"stage_d"), ("Stage E", R/"stage_e/STAGE_E_RESEARCH_FREEZE.sha256", R/"stage_e"), ("Stage F0", F/"STAGE_F0_RESULT_FREEZE.sha256", F), ("A002", F/"a002/SHA256SUMS_A002_RESULT.txt", F), ("F1 protocol V3 + Luna", F/"SHA256SUMS_F1_FREEZE_V3.txt", F), ("F1 result", F/"STAGE_F1_RESEARCH_FREEZE.sha256", F), ("G pre-opening", G/"SHA256SUMS_G_PREOPEN_FREEZE.txt", G), ("G Validation", G/"SHA256SUMS_G_VALIDATION_FREEZE.txt", G)]
def ok(x):
    b, l = x; h, n = l.split(None, 1); n = n.lstrip("*").strip()
    try: return n, hashlib.sha256(open("\\\\?\\"+str((b/n).resolve()), "rb").read()).hexdigest() == h
    except OSError: return n, False
out = {}
with ThreadPoolExecutor(8) as ex:
    for name, m, b in M: r = list(ex.map(ok, [(b, l) for l in m.read_text("utf8").splitlines() if l.strip() and l[0] != "#"])); out[name] = dict(manifest_sha256=hashlib.sha256(m.read_bytes()).hexdigest(), files=len(r), ok=sum(x for _, x in r), bad=[n for n, x in r if not x]); print(name, out[name]["ok"], "/", len(r), out[name]["bad"][:3])
Path(sys.argv[1]).open("x").write(json.dumps(dict(all_ok=all(not x["bad"] for x in out.values()), manifests=out), indent=1))
