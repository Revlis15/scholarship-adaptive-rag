"""Run the frozen ../seal.py unchanged except two declared, asserted substitutions (CLAUDE_MODEL_CONFIGURATION_AMENDMENT.md):
1. alias gate: "opus" -> "claude-sonnet-5-5" (the owner-selected judge model);
2. rationale longer than 60 words: recorded as a compliance note for review instead of raising. Judgments are never edited.
Usage from stage_c/evaluation: python -B claude_sonnet/seal_sonnet.py claude inbox/claude [--seal]"""
import hashlib
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
FROZEN_SHA = "91e3186dadf4a792bfa0668771a9a8b4715e6b3931964b031df08288f775f2d8"
notes = []


def source():
    raw = (ROOT/"seal.py").read_bytes()
    assert hashlib.sha256(raw).hexdigest() == FROZEN_SHA
    s = raw.decode("utf8").replace("\r\n", "\n")
    for old, new in (('r["alias"]=="opus"', 'r["alias"]==r["model"]=="claude-sonnet-5-5" and r["reasoning"]=="medium"'),
                     ('raise ValueError("prompt compliance review")', 'NOTES.append(y["item_id"])')):
        assert s.count(old) == 1
        s = s.replace(old, new)
    return s


if __name__ == "__main__":
    assert __debug__ and sys.argv[1] == "claude"
    os.chdir(ROOT)
    sys.path.insert(0, str(ROOT))
    exec(compile(source(), "seal.py[sonnet]", "exec"), {"__name__": "__main__", "NOTES": notes})
    print("rationale_over_60_words", len(notes))
