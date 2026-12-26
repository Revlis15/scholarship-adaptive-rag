"""One blinded batch for all 66 held-out questions: C00, G024, G024R. Adaptive reuses the judged G024/G024R items. Same item format, redaction and dedup as Stage F. Prints counts only."""
import random
import joint_data as D
import build_packets_f as B
SEED, REPEATS = 20261226, {"C00": 7, "G024": 7, "G024R": 6}
def used(): return B.used() | {r["item_id"] for r in B.P.jl(D.F/"evaluation/TREATMENT_MAPPING_SEALED.jsonl")}
def main(out=D.E, ready=True):
    if ready: assert D.J(D.G/"test/TEST_TECHNICAL_RESULT.json")["mandatory_passed"]
    q = sorted(D.split_of()); rng = random.Random(SEED); pairs = [dict(config=a, qid=x) for a, n in REPEATS.items() for x in rng.sample(q, n)]
    m = B.build({a: D.answers(a) for a in D.ARMS}, pairs, D.gold(), out, used(), SEED); assert m["main"]+m["shared_answers"]+m["generation_failures"] == 198 and m["main"]+m["repeat"] <= 218
    (out/"REPEAT_SAMPLE.json").open("x").write(D.json.dumps(dict(seed=SEED, pairs=pairs), indent=1)); return {k: v for k, v in m.items() if k != "packets"}
if __name__ == "__main__": print(main())
