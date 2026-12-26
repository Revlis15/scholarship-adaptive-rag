"""Offline tests for the preprocessing study (SL26-RP1-PP). Run: python -I test_pp.py
Checks the built representations against the frozen corpus and the research_rp chunk-set contract. Prints counts only."""
from __future__ import annotations

import collections
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
PP = HERE.parent
REPR = PP / "representations"
PH = PP.parent.parent
SRC = Path(r"D:\VSC\Đồ án 2026\ScholarLens-Phase11-Gold-Structure\src")
E004M = PP.parent / "stage_c" / "inputs" / "e004m_chunks.jsonl"
EXT = PH.parent / "dataset_final_acceptance" / "frozen_evaluation" / "SL26-HISTORICAL-EVAL-FROZEN-V1" / "benchmark" / "extended"
DEV = PH / "stage_b_r1_gate_closure_20261212" / "evidence" / "ra03" / "dev73_labelfree_v1.jsonl"
TOK = Path(r"C:\Users\admin\AppData\Local\Temp\claude\s\373323254901\scratchpad\tok_bge")
CHUNK_KEYS = {"chunk_id", "document_id", "ordinal", "text", "text_sha256", "locators", "section_path", "chunking_hash",
              "parser_key", "char_start", "char_end", "input_tokens"}
ARMS = ("P01", "P02", "P02P", "P03", "P06")
NUM = re.compile(r"\d+(?:[.,/:-]\d+)*")
sys.path.insert(0, str(SRC))
sys.path.insert(0, str(HERE))
from sarag.contracts.ids import canonical_json, content_id  # noqa: E402
import pp_build_representations as B  # noqa: E402


def jl(p: Path) -> list:
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]


def nk(t: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", t or "").casefold().split())


PARENTS = {c["chunk_id"]: c for c in jl(E004M)}


class ChunkSetContract(unittest.TestCase):
    """Same checks as research_rp.load_chunk_set (schema, text hash, content ID recipe, contiguous ordinals)."""

    def test_contract(self):
        man = json.loads((REPR / "REPRESENTATIONS_MANIFEST.json").read_text(encoding="utf-8"))
        for arm in ARMS:
            data = (REPR / f"{arm}.chunks.jsonl").read_bytes()
            self.assertEqual(hashlib.sha256(data).hexdigest(), man["arms"][arm]["chunks_jsonl_sha256"], arm)
            rows = [json.loads(x) for x in data.decode("utf-8").split("\n") if x]
            seen = {}
            for r in rows:
                self.assertEqual(set(r), CHUNK_KEYS, arm)
                self.assertTrue(r["text"].strip())
                self.assertEqual(hashlib.sha256(r["text"].encode()).hexdigest(), r["text_sha256"])
                ident = {k: r[k] for k in ("document_id", "parser_key", "chunking_hash", "ordinal", "text_sha256", "locators")}
                self.assertEqual(content_id("pipeline_chunk", ident), r["chunk_id"])
                self.assertEqual(r["ordinal"], seen.get(r["document_id"], -1) + 1)
                seen[r["document_id"]] = r["ordinal"]
            self.assertEqual(len(seen), 105, arm)
            ids = sorted(r["chunk_id"] for r in rows)
            self.assertEqual(hashlib.sha256(canonical_json(ids)).hexdigest(), man["arms"][arm]["chunk_ids_sha256"], arm)


class Provenance(unittest.TestCase):
    def test_every_chunk_maps_to_e004m_parent_and_evidence(self):
        for arm in ARMS:
            rows = {r["chunk_id"]: r for r in jl(REPR / f"{arm}.chunks.jsonl")}
            prov = jl(REPR / f"{arm}.provenance.jsonl")
            self.assertEqual(set(rows), {p["chunk_id"] for p in prov})
            for p in prov:
                parent = PARENTS[p["parent_chunk_id"]]
                self.assertEqual(p["evidence_text_sha256"], parent["text_sha256"])
                self.assertEqual(rows[p["chunk_id"]]["locators"], parent["locators"])
                self.assertEqual(rows[p["chunk_id"]]["document_id"], parent["document_id"])
                self.assertIsNone(p["llm_generated_context"])

    def test_window_membership_equals_control(self):
        for arm in ARMS:
            prov = jl(REPR / f"{arm}.provenance.jsonl")
            self.assertEqual(sorted(p["parent_chunk_id"] for p in prov), sorted(PARENTS), arm)

    def test_header_comes_from_own_or_placebo_metadata_only(self):
        man = json.loads((REPR / "REPRESENTATIONS_MANIFEST.json").read_text(encoding="utf-8"))
        pl = man["placebo_map"]
        self.assertTrue(all(a != b for a, b in pl.items()))
        self.assertEqual(sorted(pl.values()), sorted(pl))
        for p in jl(REPR / "P02P.provenance.jsonl"):
            if p["metadata_prefix"]:
                self.assertEqual(p["metadata_source"], "PLACEBO_OTHER_DOCUMENT:" + pl[p["document_id"]])
        for p in jl(REPR / "P02.provenance.jsonl"):
            if p["metadata_prefix"]:
                self.assertEqual(p["metadata_source"], "DOCUMENT_METADATA")


class InformationPreservation(unittest.TestCase):
    def test_cleaning_keeps_every_number_outside_removed_blocks_and_masks(self):
        """Conditions, deadlines and amounts are carried by numbers: none may disappear except inside removed noise
        blocks (page numbers, running headers, nav) or sanitation masks."""
        import glob
        docs = {}
        for f in glob.glob(str(B.DOCS / "*.json")):
            d = json.load(open(f, encoding="utf-8"))
            docs[d["source_id"]] = d
        lost = 0
        for p in jl(REPR / "P01.provenance.jsonl"):
            parent = PARENTS[p["parent_chunk_id"]]
            text = {r["chunk_id"]: r["text"] for r in jl(REPR / "P01.chunks.jsonl")} if not hasattr(self, "_t") else self._t
            self._t = text
            d = docs[p["document_id"]]
            removed = " ".join(d["blocks"][i]["text"] for i in p["removed_noise_block_ordinals"])
            allowed = collections.Counter(NUM.findall(removed)) + collections.Counter(NUM.findall(" ".join(B.MASK.findall(parent["text"]))))
            need = collections.Counter(NUM.findall(B.MASK.sub(" ", parent["text"])))
            have = collections.Counter(NUM.findall(text[p["chunk_id"]]))
            for k, v in need.items():
                if have[k] + allowed[k] < v:
                    lost += 1
        self.assertEqual(lost, 0)

    def test_table_and_metadata_arms_keep_full_evidence_text(self):
        for arm in ("P02", "P02P", "P03"):
            for r, p in zip(jl(REPR / f"{arm}.chunks.jsonl"), jl(REPR / f"{arm}.provenance.jsonl")):
                self.assertTrue(r["text"].endswith(PARENTS[p["parent_chunk_id"]]["text"]), arm)


class NoLabelLeak(unittest.TestCase):
    def test_no_dev_question_or_gold_answer_in_any_representation(self):
        qs = [nk(json.loads(l)["question"]) for l in (EXT / "GOLDEN_CORE.jsonl").read_text(encoding="utf-8").splitlines()]
        ans = [nk(json.loads(l).get("full_answer_for_review") or "") for l in (EXT / "GOLDEN_CORE.jsonl").read_text(encoding="utf-8").splitlines()]
        probes = [x for x in qs + ans if len(x) >= 40]
        blobs = [nk((REPR / f"{a}.provenance.jsonl").read_text(encoding="utf-8")) for a in ARMS]
        p04 = nk((REPR / "P04.inputs.jsonl").read_text(encoding="utf-8"))
        hits = sum(1 for x in probes for b in blobs if x in b) + sum(1 for x in probes if x in p04)
        self.assertEqual(hits, 0)

    def test_p04_inputs_hold_only_document_and_chunk(self):
        for r in jl(REPR / "P04.inputs.jsonl"):
            self.assertEqual(set(r), {"chunk_id", "document_id", "ordinal", "context_window_sha256", "messages", "rendered_prompt_tokens"})
            self.assertEqual([m["role"] for m in r["messages"]], ["system", "user"])
            self.assertIn(PARENTS[r["chunk_id"]]["text"], r["messages"][1]["content"])


class Determinism(unittest.TestCase):
    def test_rebuild_is_byte_identical(self):
        tmp = Path(tempfile.mkdtemp(prefix="pp_rebuild_"))
        try:
            subprocess.run([sys.executable, "-I", str(HERE / "pp_build_representations.py"), str(PP / "CORPUS_QUALITY_PROFILE.json"),
                            str(TOK), str(tmp)], check=True, capture_output=True)
            for arm in ARMS:
                self.assertEqual((tmp / f"{arm}.chunks.jsonl").read_bytes(), (REPR / f"{arm}.chunks.jsonl").read_bytes(), arm)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)



class ReviewAdjustments(unittest.TestCase):
    """Review 16/12: P01 never drops headings/table rows/blocks carrying conditions; P02 years never from audit stamps."""

    PROTECT = re.compile(r"(hạn|deadline|điều kiện|hồ sơ|nộp|học bổng|mức|vnđ|vnd|usd|%|ngoại trừ|lưu ý|chú ý|hướng dẫn|đăng ký|yêu cầu)", re.I)

    def test_p01_removed_blocks(self):
        import glob
        for p in sorted(glob.glob(str(B.DOCS / "*.json"))):
            d = json.load(open(p, encoding="utf-8"))
            for i in B.noise_blocks(d):
                b = d["blocks"][i]
                t = b["text"].strip()
                if B.PAGE_NO.fullmatch(t):
                    continue
                label = re.sub(r"[\s|»>/›:·•\-–—.,;!?()\[\]]+", " ", t).strip()
                if B.NAV_EXACT.fullmatch(label):  # nav label rule
                    self.assertNotRegex(b["kind"], r"^(h[1-6]|tr|th|td|metadata)$")
                    self.assertIsNone(re.search(r"\d", t))
                else:  # PDF running header/footer rule: short repeated text, no condition keyword
                    self.assertIsNone(self.PROTECT.search(t), (d["source_id"], i))

    def test_p02_year_source(self):
        man = json.loads((REPR / "REPRESENTATIONS_MANIFEST.json").read_text(encoding="utf-8"))
        audit = set(man["metadata_summary"]["edition_audit_stamp_docs_not_used_for_year"])
        for p in jl(REPR / "P02.provenance.jsonl"):
            if p["document_id"] in audit:
                self.assertNotEqual(p["year_source"], "edition")
            if p["metadata_prefix"]:
                self.assertNotIn("Tài liệu: " + p["document_id"] + "\n", p["metadata_prefix"] + "\n")

if __name__ == "__main__":
    unittest.main(verbosity=1)
