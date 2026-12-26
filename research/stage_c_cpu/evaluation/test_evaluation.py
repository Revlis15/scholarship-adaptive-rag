"""No network. Reuse existing synthetic Claude judgments as validator inputs only."""
import json
import unittest
from unittest.mock import Mock
from pathlib import Path
from audit import cal, J, rows
import analysis as a
import calibrate
import seal


def source(packet,version="claude_v21"):
    return J/version/(packet.stem+".judgments.jsonl")


def file(values):
    path=Mock()
    path.read_bytes.return_value=b"\n".join(json.dumps(v).encode() for v in values)
    return path


class EvaluationTests(unittest.TestCase):
    def test_historical_inputs(self):
        for packet in cal:
            self.assertEqual(len(seal.validate(packet,source(packet))),len(rows(packet)))

    def test_offline_intake_and_receipt_rejection(self):
        # Synthetic fixtures only. A receipt from the wrong run cannot authenticate a packet.
        from unittest.mock import patch
        with patch.object(seal,"read",return_value={"provider":"wrong"}):
            with self.assertRaises(AssertionError):
                seal.inspect(J/"claude_v21","claude",[cal[0]])
        with self.assertRaises(ValueError):
            calibrate.validate({"technical_error":"STOP"},b"",b"",b"",set(),set())

    def test_missing_duplicate_wrong_order(self):
        p=cal[0]
        data=rows(source(p))
        for bad in (data[:-1],data+[data[0]],[data[1],*data[1:]],data[::-1]):
            with self.assertRaises(ValueError):
                seal.validate(p,file(bad))

    def test_schema_and_index(self):
        packet=cal[0]
        for change in (dict(extra=0),dict(required_claims=[]),dict(vietnamese_usability=True)):
            data=rows(source(packet))
            data[0].update(change)
            with self.assertRaises(ValueError):
                seal.validate(packet,file(data))

    def test_package(self):
        jobs=list(calibrate.inputs(Path("packages/codex_calibration.zip")))
        self.assertEqual(len(jobs),140)
        self.assertEqual(len({(r[0],json.loads(r[-1])["item_id"]) for r in jobs}),140)
        with self.assertRaises(ValueError):
            list(calibrate.inputs(Path("packages/codex_dev.zip")))

    def test_gas_and_repeat(self):
        packet=cal[0]
        items=rows(packet)
        first,second=rows(source(packet)),rows(source(cal[1]))
        values=[]
        for x,y in zip(items,first,strict=True):
            kind={"ANSWER":"DIRECT","ABSTAIN":a.gas.ABSTAIN_KIND,
                  "ANSWER_AND_ACKNOWLEDGE_CONFLICT":"SOURCE_CONFLICT"}[x["gold_expected_behaviour"]]
            j0=dict(gold_answer_kind=kind,generation_failure=False)
            values.append(a.score(x,j0,y))
            self.assertIsNone(a.score(x,j0,None)["gas"])
            self.assertEqual(a.score(x,dict(j0,generation_failure=True),None)["gas"],0)
        self.assertEqual(a.gas.aggregate(values)["gas_n"],40)
        self.assertEqual(a.intervals(values)["gas"]["n_pairs"],40)
        self.assertEqual(a.dimensions(list(zip(first,second)))["abstention"]["n"],40)

    def test_contrasts_and_na(self):
        # Numerical test vectors only. No invented judgment objects.
        vectors={arm:[.5,None,1.] for arm in a.ARMS}
        pairs=a.compare(vectors)
        self.assertEqual(len(pairs),5)
        for p in pairs.values():
            self.assertEqual((p["n_pairs"],p["dropped_pairs"]),(2,1))
            self.assertEqual(p["paired_bootstrap_95"],[0,0])
        self.assertEqual(a.bias(vectors)["n_pairs"],2)
        self.assertEqual(a.paired([None],[1])["dropped_pairs"],1)

    def test_ties(self):
        self.assertAlmostEqual(a.spearman([(1,2),(1,2),(2,1)])["rho"],-1)
        self.assertIsNone(a.agreement([("x","x")])["kappa"])
        self.assertEqual(a.agreement([("x","y"),("y","x")])["kappa"],-1)


if __name__=="__main__":
    unittest.main()
