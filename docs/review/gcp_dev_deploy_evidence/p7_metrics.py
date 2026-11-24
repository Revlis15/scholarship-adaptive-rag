"""Phase 7 metrics (Cloud Monitoring API, read-only). The access token comes from gcloud and is
passed in a header only; it is never printed. Usage: python p7_metrics.py START END OUT.json [REVISION_REGEX]"""
import json
import shutil
import subprocess
import sys
import urllib.parse
import urllib.request

GCLOUD = shutil.which("gcloud") or "gcloud"
PROJECT = "scholarlens-dev"
start, end, out_path = sys.argv[1:4]
REV = sys.argv[4] if len(sys.argv) > 4 else ".*phase7-synth"
token = subprocess.run([GCLOUD, "--account=nguyenxnghia151@gmail.com", "auth", "print-access-token"],
                       capture_output=True, text=True, check=True).stdout.strip()

QUERIES = {
    "sql_cpu_utilization": ('metric.type="cloudsql.googleapis.com/database/cpu/utilization"', "ALIGN_MAX"),
    "sql_memory_utilization": ('metric.type="cloudsql.googleapis.com/database/memory/utilization"', "ALIGN_MAX"),
    "sql_memory_usage_bytes": ('metric.type="cloudsql.googleapis.com/database/memory/usage"', "ALIGN_MAX"),
    "sql_backends_by_db": ('metric.type="cloudsql.googleapis.com/database/postgresql/num_backends"', "ALIGN_MAX"),
    "run_request_latency_ms": (f'metric.type="run.googleapis.com/request_latencies" AND resource.labels.revision_name=monitoring.regex.full_match("{REV}")', "ALIGN_PERCENTILE_95"),
    "run_request_count": (f'metric.type="run.googleapis.com/request_count" AND resource.labels.revision_name=monitoring.regex.full_match("{REV}")', "ALIGN_DELTA"),
    "run_instance_count": (f'metric.type="run.googleapis.com/container/instance_count" AND resource.labels.revision_name=monitoring.regex.full_match("{REV}")', "ALIGN_MAX"),
    "run_startup_latency_ms": (f'metric.type="run.googleapis.com/container/startup_latencies" AND resource.labels.revision_name=monitoring.regex.full_match("{REV}")', "ALIGN_PERCENTILE_99"),
    "run_memory_utilization": (f'metric.type="run.googleapis.com/container/memory/utilizations" AND resource.labels.revision_name=monitoring.regex.full_match("{REV}")', "ALIGN_PERCENTILE_99"),
    "run_cpu_utilization": (f'metric.type="run.googleapis.com/container/cpu/utilizations" AND resource.labels.revision_name=monitoring.regex.full_match("{REV}")', "ALIGN_PERCENTILE_99"),
}


def fetch(flt: str, aligner: str) -> list:
    params = {"filter": flt, "interval.startTime": start, "interval.endTime": end,
              "aggregation.alignmentPeriod": "300s", "aggregation.perSeriesAligner": aligner}
    url = f"https://monitoring.googleapis.com/v3/projects/{PROJECT}/timeSeries?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            body = json.load(r)
    except urllib.error.HTTPError as e:
        return [{"error": e.code}]
    series = []
    for ts in body.get("timeSeries", []):
        labels = {**ts.get("resource", {}).get("labels", {}), **ts.get("metric", {}).get("labels", {})}
        keep = {k: labels[k] for k in ("service_name", "revision_name", "database", "response_code_class", "state", "database_id") if k in labels}
        vals = []
        for p in ts.get("points", []):
            v = p["value"]
            vals.append(v.get("doubleValue", v.get("int64Value")))
        nums = [float(x) for x in vals if x is not None]
        series.append({**keep, "points": len(nums), "max": max(nums) if nums else None,
                       "sum": sum(nums) if nums else None})
    return series


out = {"window": {"start": start, "end": end}, **{k: fetch(*v) for k, v in QUERIES.items()}}
with open(out_path, "w", encoding="utf-8") as f:
    json.dump(out, f, indent=1)
print(json.dumps(out, indent=1))
