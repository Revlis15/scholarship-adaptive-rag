"""Release only verified Sol calibration. All writes are local and idempotent."""
import datetime
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import dev as d
from dev import b, sha, read, HERE, CONFIG, MODEL, persist, encode


def main():
    assert __debug__ and Path.cwd()==b.ROOT
    assert b.status()==dict(completed=140,missing=[],review=[])
    assert d.fingerprint()==read(HERE/"dev_canary.json")["dev_fingerprint"]
    assert d.postcheck.manifest(b.ROOT/"SHA256SUMS_JUDGE_ISOLATION.txt")>0
    assert d.postcheck.manifest(b.ROOT/"inbox/cal/SHA256SUMS.txt")==995
    out=HERE/"guest_auth_post.json"
    if not out.exists():
        persist(out,encode(dict(b.check("auth"),time=b.now())))
    summary=d.postcheck.verify()
    assert summary["result"]["status"]=="PASS_TECHNICAL_CHECK"
    target=HERE/"JUDGE_CALIBRATION_SUMMARY.json"
    persist(target,encode(summary))
    start,end=[datetime.datetime.fromisoformat(summary[k]) for k in ("first_utc","last_utc")]
    elapsed=(end-start).total_seconds()
    usage=summary["provider_usage"]
    estimates={k:round(v*395/140) for k,v in usage.items()}
    persist(HERE/"CODEX_SOL_USAGE_SUMMARY.json",encode(dict(
        model=MODEL,reasoning="medium",cli=summary["cli"],snapshot="UNVERIFIED",
        first_utc=start.isoformat(),last_utc=end.isoformat(),elapsed_seconds=elapsed,
        seconds_per_item=elapsed/140,actual=usage,first_gate=summary["first_job_gate"],
        post_gate=summary["post_gate"],dev_proxy_tokens=estimates,dev_proxy_hours=elapsed*395/140/3600,
        caveat="Linear calibration proxy. Dev inputs differ. No quota waits included. Limits are account-wide.")))
    persist(HERE/"SOL_FREEZE.json",encode(dict(config=CONFIG,model=MODEL,reasoning="medium",
        calibration=sha(b.DEST/"SHA256SUMS.txt"),summary=sha(target),worker=sha(HERE/"isolated_item.py"))))
    print(summary["status"],summary["unique_sessions"],summary["verified_files"],elapsed,usage)


if __name__=="__main__":
    main()
