"""Turns label-free online records into generation items for C00, G024, ADAPTIVE and optional G024R. Identical prompts are generated once.
Same code for Dev replay, V001 and T900. Needs the modes never and adaptive, plus always for G024R. No label, Gold or score is read."""
import json
import pipeline as P, stage_c_prompt as GP
MODE = dict(C00="never", G024="never", ADAPTIVE="adaptive", G024R="always")
def items(records, questions, frames, swap, arms=("C00", "G024", "ADAPTIVE")):
    """records = {(qid, mode): record}; frames = {"C00"|"G024": (head, tail)}. Returns (unique items, {(arm, qid): item_key}, {arm: bundle rows})."""
    out, use, bundles, first = [], {}, {a: [] for a in arms}, {}
    for a in arms:
        for q, t in questions:
            r = records[q, MODE[a]]; ps = r["passages"]; fam = "C00" if a == "C00" else "G024"; head, tail = frames[fam]; user = GP.render_user(t, ps); h = P.sha(head+user+tail)
            assert [p["chunk_id"] for p in ps] == r["shown"] and (fam == "C00" or h == r["prompt_sha256"]), (a, q)  # the online run used the G024 frame
            bundles[a].append(dict(qid=q, question=t, k=len(ps), passages=ps, prompt_sha256=h))
            if h not in first:
                first[h] = f"{fam}{'R' if r['reranked'] else ''}-{q}"
                out.append(dict(item_key=first[h], system=GP.SYSTEM_PROMPT if fam == "C00" else GP.SYSTEM_PROMPT.replace(*swap), user=user, user_message_sha256=GP.sha256_text(user), context_sha256=P.sha(json.dumps([[p["label"], p["chunk_id"], P.sha(p["text"])] for p in ps], separators=(",", ":")))))
            use[a, q] = first[h]
    return out, use, bundles
