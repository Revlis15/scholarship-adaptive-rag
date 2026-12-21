"""Prepare exactly one disposable Claude workspace. Does not invoke Claude."""
import sys
from pathlib import Path
from audit import dev, repeat, agent, prompt, schema, sha, integrity, inspect_packets

if __name__=="__main__":
    integrity()
    inspect_packets()
    packet=next(p for p in dev+repeat if p.stem==sys.argv[1])
    target=Path(sys.argv[2])
    target.mkdir(exist_ok=False)
    for source,rel in [(agent,".claude/agents/sl-stage-c-judge.md"),
                       (prompt,"research_profile_20261215/stage_c/judge/"+prompt.name),
                       (schema,"research_profile_20261215/stage_c/judge/"+schema.name),
                       (packet,"packet.jsonl")]:
        dst=target/rel
        dst.parent.mkdir(exist_ok=True,parents=True)
        dst.write_bytes(source.read_bytes())
        assert sha(dst)==sha(source)
    print(Path("CLAUDE_INVOCATION.txt").read_text("utf8").replace("{RUN_ID}",packet.stem))
