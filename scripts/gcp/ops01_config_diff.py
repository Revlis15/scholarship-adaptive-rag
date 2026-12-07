"""OPS-01 / B1: diff of two Cloud Run revision or job descriptions (gcloud ... describe
--format=json), limited to what runs: image, command/args, env (plain values and secret
references by name:version), resources, probes, ports, scaling and Cloud SQL annotations, service
account, timeout, concurrency. Identity metadata (name, uid, generation, timestamps) is ignored.

    python -I ops01_config_diff.py <before.json> <after.json>
"""

import json
import sys
from pathlib import Path

KEEP_ANN = (
    "autoscaling.knative.dev/maxScale",
    "autoscaling.knative.dev/minScale",
    "run.googleapis.com/cloudsql-instances",
    "run.googleapis.com/startup-cpu-boost",
    "run.googleapis.com/cpu-throttling",
    "run.googleapis.com/execution-environment",
)


def load(path):
    d = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    spec = d["spec"]
    if "template" in spec:  # job: spec.template (execution) -> spec.template (task)
        ann = spec["template"].get("metadata", {}).get("annotations", {})
        exe = spec["template"]["spec"]
        spec = exe["template"]["spec"]
        extra = {"taskCount": exe.get("taskCount"), "maxRetries": spec.get("maxRetries")}
    else:
        ann = d["metadata"].get("annotations", {})
        extra = {"containerConcurrency": spec.get("containerConcurrency")}
    c = spec["containers"][0]
    env = {}
    for e in c.get("env", []):
        ref = e.get("valueFrom", {}).get("secretKeyRef")
        env[e["name"]] = f"secret:{ref['name']}:{ref['key']}" if ref else e.get("value")
    return {
        "serviceAccountName": spec.get("serviceAccountName"),
        "timeoutSeconds": spec.get("timeoutSeconds"),
        "image": c.get("image"),
        "command": c.get("command"),
        "args": c.get("args"),
        "env": env,
        "resources": c.get("resources"),
        "ports": c.get("ports"),
        "startupProbe": c.get("startupProbe"),
        "annotations": {k: v for k, v in ann.items() if k in KEEP_ANN},
        **extra,
    }


a, b = load(sys.argv[1]), load(sys.argv[2])
diff = {}
for k in sorted(set(a) | set(b)):
    if k == "env":
        for n in sorted(set(a["env"]) | set(b["env"])):
            if a["env"].get(n) != b["env"].get(n):
                # values of synthetic env only (no secret material is in env: secrets are refs)
                diff[f"env.{n}"] = [a["env"].get(n), b["env"].get(n)]
    elif a.get(k) != b.get(k):
        diff[k] = [a.get(k), b.get(k)]
print(json.dumps(diff))
