"""Stage B6 Web/API rehearsal: next start (synthetic build of e50dce2) + sarag-api, the Phase 7/8
functional harness, then deliberate wrong cutovers. Local loopback only; throwaway secrets."""
from __future__ import annotations

import json
import secrets
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rehearse import NEW, NEW_INDEX, OLD, OLD_INDEX, S, SYN, clean_env, log, url  # noqa: E402

WEB = S / "webbuild"
KEY = secrets.token_urlsafe(48)
NA = secrets.token_urlsafe(48)
PRINCIPAL = "chat@bff.internal"


def wait(u: str, secs: int = 90) -> int:
    end = time.time() + secs
    while time.time() < end:
        try:
            with urllib.request.urlopen(u, timeout=3) as r:
                return r.status
        except urllib.error.HTTPError as e:
            return e.code
        except Exception:  # noqa: BLE001
            time.sleep(1)
    return 0


def api(tree: Path, index: str, port: int, replay: bool = True, provider: str = "test-double") -> subprocess.Popen:
    env = clean_env(SARAG_DEMO_ENABLED="true", SARAG_RAG_BACKEND="postgres", SARAG_RAG_INDEX_ID=index, SARAG_RAG_PIPELINE="smoke-hashing",
                    SARAG_GENERATION_PROVIDER=provider, SARAG_RAG_PRELOAD="1", SARAG_RATE_PER_MINUTE="600",
                    SARAG_TESTERS=f"syn-tester-1@example.invalid,{PRINCIPAL}", SARAG_ENV="local-ops01-rehearsal",
                    SARAG_API_ASSERTION_KEY=KEY, SARAG_RAG_DATABASE_URL=url("sl_synth_reader", SYN), PORT=str(port),
                    SARAG_GIT_COMMIT="rehearsal")
    if replay:
        env["SARAG_REPLAY_DATABASE_URL"] = url("sl_synth_replay", SYN)
    out = open(S / "evidence" / f"api-{port}.log", "w", encoding="utf-8")
    p = subprocess.Popen([str(tree / ".venv/Scripts/sarag-api.exe")], env=env, stdout=out, stderr=subprocess.STDOUT)
    p.health = wait(f"http://127.0.0.1:{port}/health")  # type: ignore[attr-defined]
    return p


def web(api_port: int, port: int, label: str = "test-double") -> subprocess.Popen:
    env = clean_env(NEXTAUTH_URL="https://scholarlens.example", NEXTAUTH_SECRET=NA, SARAG_DATABASE_URL=url("sl_synth_app", SYN),
                    CHAT_PROVIDER="rag", SARAG_API_URL=f"http://127.0.0.1:{api_port}", SARAG_API_ASSERTION_KEY=KEY,
                    SARAG_RAG_PRINCIPAL=PRINCIPAL, SARAG_RAG_GENERATION_LABEL=label, SARAG_ALLOWED_EMAILS="syn-tester-1@example.invalid",
                    CHAT_USER_PER_MINUTE="4", CHAT_USER_PER_DAY="40", CHAT_GUEST_PER_MINUTE="4", CHAT_GUEST_PER_DAY="40",
                    CHAT_GUEST_GLOBAL_PER_DAY="100", CHAT_GLOBAL_INFLIGHT="2", CHAT_DAILY_TOKEN_BUDGET="400000",
                    GOOGLE_CLIENT_ID="rehearsal.apps.googleusercontent.com", GOOGLE_CLIENT_SECRET=secrets.token_urlsafe(24), PORT=str(port), NODE_ENV="production")
    out = open(S / "evidence" / f"web-{port}.log", "w", encoding="utf-8")
    p = subprocess.Popen(["node", "node_modules/next/dist/bin/next", "start", "-p", str(port)], cwd=WEB, env=env, stdout=out, stderr=subprocess.STDOUT)
    p.health = wait(f"http://127.0.0.1:{port}/api/health")  # type: ignore[attr-defined]
    return p


def harness(port: int, name: str) -> dict:
    env = clean_env(PHASE7_BASE=f"http://127.0.0.1:{port}", PHASE7_ORIGIN="https://scholarlens.example", PHASE7_ASK="1", PHASE8_RAG="1",
                    PHASE7_USER_PER_MINUTE="4", SARAG_DATABASE_URL=url("sl_synth_app", SYN), NEXTAUTH_SECRET=NA)
    t0 = time.time()
    p = subprocess.run(["node", "scripts/phase7-functional.mjs"], cwd=WEB, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
    (S / "evidence" / f"harness-{name}.log").write_text(p.stdout + "\n" + p.stderr[-2000:], "utf-8")
    checks = [json.loads(l) for l in p.stdout.splitlines() if l.startswith("{") and '"phase7_check"' in l]
    summ = [json.loads(l) for l in p.stdout.splitlines() if '"phase7_summary"' in l]
    return {"exit": p.returncode, "checks": len(checks), "passed": sum(c["pass"] for c in checks),
            "failed": [c["test"] for c in checks if not c["pass"]], "summary": summ[-1] if summ else None, "s": round(time.time() - t0)}


def stop(*ps: subprocess.Popen) -> None:
    for p in ps:
        p.terminate()
        try:
            p.wait(10)
        except subprocess.TimeoutExpired:
            p.kill()


def scenario(name: str, api_tree: Path, index: str, replay: bool = True, label: str = "test-double") -> dict:
    a = api(api_tree, index, 8010, replay)
    w = web(8010, 3310, label)
    try:
        r = harness(3310, name)
    finally:
        stop(w, a)
        time.sleep(2)
    r.update(api_health=a.health, web_health=w.health)  # type: ignore[attr-defined]
    return r


if __name__ == "__main__":
    which = sys.argv[1:] or ["pair", "api_old_index", "label_mismatch", "web_new_api_old"]
    if "pair" in which:
        r = scenario("pair", NEW, NEW_INDEX)
        log("e2e.paired_new_web_new_api_new_index", r["exit"] == 0 and not r["failed"] and r["checks"] > 0, **r)
    if "api_old_index" in which:
        r = scenario("api_old_index", NEW, OLD_INDEX)
        log("e2e.misconfig_api_points_at_old_index", bool(r["failed"]), **r)
    if "label_mismatch" in which:
        r = scenario("label_mismatch", NEW, NEW_INDEX, label="gemini")
        log("e2e.misconfig_generation_label_mismatch", bool(r["failed"]), **r)
    if "web_new_api_old" in which:
        r = scenario("web_new_api_old", OLD, OLD_INDEX, replay=False)
        log("e2e.unpaired_new_web_old_api_image", bool(r["failed"]), **r)
    if "pair_again" in which:
        r = scenario("pair_again", NEW, NEW_INDEX)
        log("e2e.forward_recovery_pair_again", r["exit"] == 0 and not r["failed"], **r)
