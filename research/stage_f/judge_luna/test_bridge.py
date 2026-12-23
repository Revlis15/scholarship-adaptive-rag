"""Offline tests. Never create judge responses or call a provider."""
import base64
import json
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parent))
import bridge as b
import run_verified as runner


class BridgeTests(unittest.TestCase):
    def test_frozen_queue(self):
        queue=list(b.c.inputs(b.PACKAGE))
        self.assertEqual(len(queue),140)
        for i,(name,_,p,s,line) in enumerate(queue):
            ident=json.loads(line)["item_id"]
            payload=json.loads((b.DEST/"jobs"/name/(ident+".json")).read_bytes())
            self.assertEqual([base64.b64decode(payload[k]) for k in ("prompt","schema","line")],[p,s,line])
            self.assertEqual(name,b.c.NAMES[min(i//40,3)])

    def test_denies_foreign_input(self):
        for payload in [b"{}",b"{}{}",b'{"line":"x","schema":"","prompt":""}']:
            with self.assertRaises(ValueError):
                b.validate_next(payload)

    def test_order_and_reservation(self):
        job=(b.DEST/"jobs/cal_run1/CAL-00.json").read_bytes()
        wrong=(b.DEST/"jobs/cal_run1/CAL-01.json").read_bytes()
        with patch.object(Path,"exists",return_value=False),patch.object(Path,"is_file",return_value=True):
            self.assertEqual(b.validate_next(job),("cal_run1","CAL-00"))
            with self.assertRaises(ValueError):
                b.validate_next(wrong)
        with patch.object(Path,"exists",return_value=False),patch.object(Path,"is_file",return_value=False):
            with self.assertRaises(ValueError):
                b.validate_next(job)

    def test_preserve_ambiguous(self):
        with patch.object(b,"status",return_value={"review":["cal_run1/CAL-00"]}),patch.object(Path,"is_dir",return_value=False):
            with self.assertRaises(RuntimeError):
                runner.recovery(Path("never-write"))

    def test_negative_cmd(self):
        x=subprocess.run([str(b.HERE/"bridge.cmd")],input=b"{}",capture_output=True)
        self.assertNotEqual(x.returncode,0)
        self.assertEqual(x.stdout,b"")
        self.assertIn(b"invalid envelope",x.stderr)

    def test_canary_evidence(self):
        proof=json.loads((b.HERE/"canary_release.json").read_bytes())
        self.assertEqual(b.fingerprint(),proof["fingerprint"])
        self.assertEqual(proof["positive_controls"],14)
        one,two=proof["first"],proof["second"]
        self.assertEqual(one["markers_written"],3)
        self.assertEqual(two["prior_markers_absent"],3)
        for r in [one,two]:
            self.assertEqual(len(r["blocked"]),14)
            self.assertEqual(r["caps"],0)
            self.assertFalse(r["direct_egress"] or r["unapproved_connect"] or r["host_socket"])
            self.assertTrue(r["preview_no_host_context"] and r["no_new_privs"])
            self.assertFalse(any(x.startswith("/mnt/") for x in r["mounts"]))

    def test_connect_policy(self):
        # Parse just this pure function. Linux-only launcher imports are not needed here.
        import ast
        mod=ast.parse((b.HERE/"linux.py").read_text("utf8"))
        scope={}
        allowed=[x for x in mod.body if (isinstance(x,ast.FunctionDef) and x.name=="allowed") or
                 (isinstance(x,ast.Assign) and x.targets[0].id=="HOSTS")]
        exec(compile(ast.Module(body=allowed,type_ignores=[]),"relay","exec"),scope)
        for host in ("127.0.0.1:443","host.docker.internal:443","chatgpt.com.attacker:443",
                     "api.openai.com:443","chatgpt.com:80","auth.openai.com@localhost:443"):
            self.assertIsNone(scope["allowed"](f"CONNECT {host} HTTP/1.1\r\n\r\n".encode()))
        self.assertEqual(scope["allowed"](b"CONNECT chatgpt.com:443 HTTP/1.1\r\n\r\n"),"chatgpt.com")


if __name__=="__main__":
    unittest.main(verbosity=2)
