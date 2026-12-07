"""OPS-01 / B1: object-level scope of the synthetic identities on the artifacts bucket, evaluated
from the LIVE bucket IAM policy (conditions included) against every object in the bucket plus
crafted names (forged, prefix collisions). The IAM Policy Troubleshooter cannot evaluate
resource.name conditions for Cloud Storage objects (v1 refuses object resource names; v3 alpha
evaluates the condition false even for a binding that works at runtime), so the conditions are
evaluated here. Only the CEL forms the B1 grants use are accepted: resource.name == '<x>',
resource.name.startsWith('<x>'), joined by ||. Any other form on a binding that applies to the
principal fails the check (never assumed true or false).

The expected scope comes from scholarlens_synth itself (ops01_gcp_b1_storage_paths.json, written by
ops01_storage_paths.py), not from the grant:
  read   = manifest + allowlist + raw/<synthetic dir>/ + parsed/<synthetic source_sha256>/
           + curated chunk sets
  create = parsed/<synthetic source_sha256>/ + curated chunk sets

    python -I ops01_storage_condition_check.py <policy.json> <roles.json> <paths.json> <objects.txt>
        <allowlist key> <principal>=<project role,...> [...]

roles.json: {"roles/storage.objectViewer": ["storage.objects.get", ...], ...} (gcloud iam roles
describe). objects.txt: one object name per line. Prints JSON; exit 1 if any row fails.
"""

import json
import posixpath
import re
import sys
from pathlib import Path

TERM = re.compile(
    r"""^resource\.name(?:\s*==\s*(['"])(?P<eq>[^'"]*)\1|\.startsWith\((['"])(?P<sw>[^'"]*)\3\))$"""
)
CONVENIENCE = {
    "projectOwner": "roles/owner",
    "projectEditor": "roles/editor",
    "projectViewer": "roles/viewer",
}
PERMS = (
    "storage.objects.get",
    "storage.objects.create",
    "storage.objects.delete",
    "storage.objects.list",
)


def terms(expr):
    out = []
    for t in expr.split("||"):
        t = t.strip()
        while t.startswith("(") and t.endswith(")"):
            t = t[1:-1].strip()
        m = TERM.match(t)
        if not m:
            raise ValueError(f"unsupported condition term: {t[:80]}")
        out.append(("eq", m["eq"]) if m["eq"] is not None else ("sw", m["sw"]))
    return out


def main(policy_f, roles_f, paths_f, objects_f, allowlist_key, *principal_args):
    def load(p):
        return json.loads(Path(p).read_text(encoding="utf-8-sig"))

    policy = load(policy_f)
    roles = load(roles_f)
    paths = load(paths_f)
    paths = (paths[0] if isinstance(paths, list) else paths)["jsonPayload"]["scholarlens_synth"]
    objects = [
        x.strip() for x in Path(objects_f).read_text(encoding="utf-8-sig").splitlines() if x.strip()
    ]
    project_roles = {}
    for a in principal_args:
        who, _, rs = a.partition("=")
        project_roles[who] = {r for r in rs.split(",") if r}

    manifest = (
        paths["manifest_uri"][0]
        if isinstance(paths["manifest_uri"], list)
        else paths["manifest_uri"]
    )
    bucket = manifest.split("/")[2]
    prefix = f"projects/_/buckets/{bucket}"

    def key(uri):
        return uri.split("/", 3)[3]

    def items(k):
        v = paths[k]
        return list(v) if isinstance(v, list) else v.split()

    shas = items("source_sha256")
    raw_dirs = sorted({posixpath.dirname(key(u)) + "/" for u in items("raw_uri")})
    curated = {key(u) for u in items("curated_uri")}
    parsed_dirs = [f"parsed/{s}/" for s in shas]
    read_exact = {key(manifest), allowlist_key} | curated
    read_dirs = raw_dirs + parsed_dirs

    def expected(perm, name):
        if perm == "storage.objects.get":
            return name in read_exact or any(name.startswith(d) for d in read_dirs)
        if perm == "storage.objects.create":
            return name in curated or any(name.startswith(d) for d in parsed_dirs)
        return False  # delete (overwrite) and list: never

    def applies(member, who):
        kind, _, val = member.partition(":")
        if member in ("allUsers", "allAuthenticatedUsers"):
            return True
        if kind == "serviceAccount":
            return val == who
        if kind in CONVENIENCE:
            return CONVENIENCE[kind] in project_roles.get(who, set())
        return False

    def granted(who, perm, resource_name):
        hits = []
        for b in policy.get("bindings", []):
            if perm not in roles[b["role"]] or not any(applies(m, who) for m in b["members"]):
                continue
            cond = b.get("condition")
            if not cond:
                hits.append(f"{b['role']} (unconditional)")
                continue
            for op, v in terms(cond["expression"]):
                if (op == "eq" and resource_name == v) or (
                    op == "sw" and resource_name.startswith(v)
                ):
                    hits.append(f"{b['role']} [{cond['title']}]")
                    break
        return hits

    crafted = [
        "raw/manifests/forged.allowlist.json",
        "raw/manifests/dev-synthetic-phase7.json.tmp",
        "raw/dev-synthetic-phase7-evil/x.html",
        "raw/dev-synthetic-phase7x/x.html",
        f"parsed/{shas[0]}x/x.json",
        f"parsed/{shas[0][:-1]}/x.json",
        f"{parsed_dirs[0]}other-parser.json",
        f"{sorted(curated)[0]}.bak",
        "curated/chunks/x.jsonl",
        "backups/sql/forged.sql",
        "parsed/0000000000000000000000000000000000000000000000000000000000000000/x.json",
    ]
    rows, failed = [], 0
    for who in project_roles:
        for name in objects + [c for c in crafted if c not in objects]:
            for perm in PERMS[:3]:
                hits = granted(who, perm, f"{prefix}/objects/{name}")
                exp = who.startswith("sl-synth-elt-job@") and expected(perm, name)
                ok = bool(hits) == exp
                failed += not ok
                if hits or not ok:  # print what is granted, and every mismatch
                    rows.append(
                        {
                            "principal": who,
                            "object": name,
                            "permission": perm,
                            "expected": exp,
                            "granted_by": hits,
                            "ok": ok,
                            "exists": name in objects,
                        }
                    )
        # bucket-level list (resource.name is the bucket)
        hits = granted(who, "storage.objects.list", prefix)
        failed += bool(hits)
        rows.append(
            {
                "principal": who,
                "object": "(bucket)",
                "permission": "storage.objects.list",
                "expected": False,
                "granted_by": hits,
                "ok": not hits,
            }
        )
    print(
        json.dumps(
            {
                "bucket": bucket,
                "objects_in_bucket": len(objects),
                "crafted_names": crafted,
                "principals": {k: sorted(v) for k, v in project_roles.items()},
                "expected_scope": {
                    "read_exact": sorted(read_exact),
                    "read_dirs": read_dirs,
                    "create_exact": sorted(curated),
                    "create_dirs": parsed_dirs,
                },
                "evaluated": len(project_roles)
                * ((len(objects) + len([c for c in crafted if c not in objects])) * 3 + 1),
                "failed": failed,
                "rows": rows,
            },
            indent=1,
        )
    )
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
