"""Derives exec_t/ (Final Test) from the frozen Validation code. Every replacement is listed with its exact count; anything else stays byte-identical."""
import hashlib, json, shutil
from pathlib import Path
X = Path(__file__).resolve().parent; T = X.parent/"exec_t"; T.mkdir()
names = [("G-V-", "G-T-"), ("stage-g-v001-", "stage-g-t900-")]
EDIT = {
 "build_g.py": [("STAGEC-G-V001-V1-20261224", "STAGEC-G-T900-V1-20261224", 1), ('"G-V-ONLINE", 30,', '"G-V-ONLINE", 36,', 1), ("len(rec) == 90", "len(rec) == 108", 1), ('G/"validation"', 'G/"test"', 1), ('SL26-RP1-STAGE-G-PROTOCOL-V3', 'SL26-RP1-STAGE-G-PROTOCOL-V3', 1)],
 "check_g.py": [("len(rec) == 90", "len(rec) == 108", 1), ("len(w) == 30 for w", "len(w) == 36 for w", 1), ("share=k/30", "share=k/36", 1), ('G/"validation"', 'G/"test"', 1), ("VALIDATION_TECHNICAL_RESULT", "TEST_TECHNICAL_RESULT", 1),
   ("passed=all(all(x.values()) if isinstance(x, dict) else x for x in t.values())", 'mandatory_passed=all(x for n, x in t.items() if n != "T1_repeat_9_of_10"), repeat_gate_nonblocking=t["T1_repeat_9_of_10"]', 1)],
 "stage_g_gen.py": [], "sequence_g.sh": [], "startup_g.sh": [], "vm_g.ps1": [("STAGEC-G-V001-V1-20261224", "STAGEC-G-T900-V1-20261224", 1), ("sl-stageg-", "sl-stageg-t-", 1), ("stagec-stage-g-bundle-", "stagec-stage-g-t900-bundle-", 1), ("sl26-stage-g-validation", "sl26-stage-g-test", 1), ("Stage G Validation:", "Stage G Final Test:", 1), ("rp1-g-models-read-temp", "rp1-gt-models-read-temp", 1)],
 "put_g.sh": [], "watch_g.sh": [("STAGEC-G-V001-V1-20261224", "STAGEC-G-T900-V1-20261224", 1)], "revoke_models.ps1": []}
for n, ed in EDIT.items():
    b = (X/n).read_bytes(); s = b.decode("utf8")
    for a, z, k in ed: assert s.count(a) == k, (n, a, s.count(a)); s = s.replace(a, z)
    for a, z in names: s = s.replace(a, z)
    (T/n).write_bytes(s.encode("utf8"))
shutil.copytree(X/"configs_dev", T/"configs_dev"); (T/"upload").mkdir()  # only the model prefixes are read from configs_dev
s = (X/"open_split.py").read_text("utf8")
for a, z in ((' Final Test is refused by this version.', ' Only TEST is accepted by this version.'), ('["VALIDATION"]: raise SystemExit("only VALIDATION is approved")', '["TEST"]: raise SystemExit("only TEST is approved")'), ('(G/"SHA256SUMS_G_PREOPEN_FREEZE.txt").read_text("utf8").splitlines():', '(G/"SHA256SUMS_G_PREOPEN_FREEZE.txt").read_text("utf8").splitlines()+(G/"SHA256SUMS_G_TEST_PREOPEN_FREEZE.txt").read_text("utf8").splitlines():'), ('v = rows("VALIDATION"); assert len(v) == 30', 'v = rows("TEST"); assert len(v) == 36'), ('stage-g-v001-', 'stage-g-t900-'), ('print("opened VALIDATION"', 'print("opened TEST"')): assert s.count(a) == 1, a; s = s.replace(a, z)
(T/"open_split.py").write_bytes(s.encode("utf8"))
