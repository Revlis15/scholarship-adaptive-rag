"""Fake worker only. Packets are the synthetic calibration packets; no provider call, no Dev content dispatched."""
import base64
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parent))
import controller as c
import seal_sonnet

SRC = c.audit.cal[3]
ROWS = c.audit.rows(SRC)
GOOD = {y["item_id"]: y for y in c.audit.rows(c.audit.J/"claude_v21/cal_order_probe.judgments.jsonl")}


class Fake:
    def __init__(self, script):
        self.script, self.calls, self.n = list(script), [], 0

    def guest(self, mode, req=None, timeout=90):
        ids = [json.loads(x)["item_id"] for x in base64.b64decode(req["files"]["packet.jsonl"]).splitlines()]
        self.calls.append(ids)
        self.n += 1
        kind = self.script.pop(0) if self.script else "ok"
        if kind == "crash":
            return types.SimpleNamespace(returncode=1, stdout=b"", stderr=b"boom")
        out = [dict(GOOD[i]) for i in ids]
        if kind == "bad_item":
            out[2] = out[2] | {"required_claims": []} if out[2]["required_claims"] else out[2] | {"abstention": "x"}
        if kind == "long":
            out[0]["rationale"] = " ".join(["a"]*61)
        if kind == "swap":
            out[0], out[1] = out[1], out[0]
        model = "claude-opus-5-5" if kind == "drift" else c.MODEL
        msg = lambda *content: dict(type="assistant", message=dict(model=model, content=list(content)))
        ev = [dict(type="system", subtype="init", model=c.MODEL, claude_code_version=c.CLI.split()[0], tools=["Read", "Write"], mcp_servers=[],
                   plugins=[], apiKeySource="none", session_id=f"s{id(self)}-{self.n}"),
              msg(dict(type="tool_use", id="1", name="Read", input=dict(file_path="/work/"+c.PROMPT_REL))),
              dict(type="user", message=dict(content=[dict(type="tool_result", tool_use_id="1")])),
              dict(type="result", subtype="success", is_error=False, num_turns=2, result="read "+("" if kind == "noconfirm" else c.CONFIRM),
                   modelUsage={model: {}}, duration_ms=1)]
        if kind == "limit":
            ev[1]["message"]["model"] = "<synthetic>"
            ev[3]["is_error"] = True
        if kind == "escape":
            ev[1]["message"]["content"].append(dict(type="tool_use", id="2", name="Read", input=dict(file_path="/etc/passwd")))
            ev[2]["message"]["content"].append(dict(type="tool_result", tool_use_id="2"))
        j = dict(stream=base64.b64encode(b"\n".join(json.dumps(e).encode() for e in ev)).decode(), exit_code=1 if kind == "limit" else 0,
                 started=c.now(), ended=c.now(), new_files=[] if kind == "limit" else [req["output"]], stderr_tail="", inputs_unchanged=True,
                 output=None if kind == "limit" else base64.b64encode(b"".join(json.dumps(o, ensure_ascii=False).encode()+b"\n" for o in out)).decode())
        return types.SimpleNamespace(returncode=0, stdout=json.dumps(dict(job=j)).encode(), stderr=b"")


GATE = dict(ready=True, logged_in=True, plan="pro", token_minutes_left=400, session=dict(used=5, detail=""), week=dict(used=1, detail=""))


class T(unittest.TestCase):
    def go(self, *script, phase="dev", tmp=None):
        self.tmp = tmp or Path(self.enterContext(tempfile.TemporaryDirectory()))
        fake = Fake(script)
        with patch.object(c, "EVID", self.tmp/"e"), patch.object(c, "guest", fake.guest), patch.object(c, "HERE", self.tmp), \
                patch.object(c, "fingerprint", lambda: {}), patch.object(c, "quota", lambda: GATE), contextlib.redirect_stdout(io.StringIO()):
            runner = c.Runner(phase, self.tmp/"out", 1, 10)
            err = None
            try:
                runner.run([SRC])
            except c.Stop as e:
                err = str(e)
        return fake, err

    def receipt(self):
        return c.audit.read(self.tmp/"out"/(SRC.stem+".receipt.json"))

    def test_ok_then_resume_without_new_call(self):
        f, err = self.go("ok")
        self.assertIsNone(err)
        self.assertEqual(self.receipt()["count"], 20)
        f, err = self.go("ok", tmp=self.tmp)
        self.assertEqual((f.calls, err), ([], None))

    def test_interruption_is_preserved_and_rerun(self):
        f, err = self.go("crash", "limit", "ok")
        self.assertIsNone(err)
        self.assertEqual(len(list((self.tmp/"e/dev"/SRC.stem).glob("attempt_*/review.json"))), 3)

    def test_attempt_budget(self):
        f, err = self.go("crash", "crash", "crash", "ok")
        self.assertIn("INCOMPLETE", err)
        self.assertEqual(len(f.calls), 3)

    def test_single_item_retry_only_failed(self):
        f, err = self.go("bad_item", "ok")
        self.assertIsNone(err)
        self.assertEqual(f.calls[1], [ROWS[2]["item_id"]])
        self.assertEqual(self.receipt()["technical_retry"]["items"], [ROWS[2]["item_id"]])

    def test_no_second_item_retry(self):
        f, err = self.go("bad_item", "crash")
        self.assertIn("JUDGE_FAILURE", err)
        self.assertEqual(len(f.calls), 2)

    def test_calibration_has_no_item_retry(self):
        f, err = self.go("bad_item", phase="calibration")
        self.assertIsNone(err)
        self.assertEqual(len(f.calls), 1)

    def test_integrity_stops(self):
        for kind in ("drift", "escape"):
            f, err = self.go(kind, "ok")
            self.assertIn("INTEGRITY", err)
            self.assertEqual(len(f.calls), 1)

    def test_format_and_confirmation_rerun(self):
        for kind in ("swap", "noconfirm"):
            f, err = self.go(kind, "ok")
            self.assertIsNone(err)
            self.assertEqual(len(f.calls), 2)

    def test_seal_adapter(self):
        self.go("long")
        ns = dict(__name__="t", NOTES=[])
        exec(compile(seal_sonnet.source(), "s", "exec"), ns)
        pairs, files = ns["inspect"](self.tmp/"out", "claude", [SRC])
        self.assertEqual((len(pairs), len(files), len(ns["NOTES"])), (20, 2, 1))
        with self.assertRaises((AssertionError, ValueError)):
            c.seal.inspect(self.tmp/"out", "claude", [SRC])

    def test_agent_and_task(self):
        a = c.agents()["sl-stage-c-judge"]
        self.assertTrue(c.audit.agent.read_text("utf8").endswith(a["prompt"]))
        self.assertNotIn("{RUN_ID}", c.task("x"))
        self.assertTrue(c.task("x").startswith("Run id = x\n") and c.CONFIRM in c.task("x"))


unittest.main()
