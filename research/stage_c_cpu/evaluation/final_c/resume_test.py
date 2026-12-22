"""Read-only replay up to the first missing job. Never dispatch."""
import sys
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path('sol').resolve()))
import dev as d

jobs=d.queue()
n=len(list((d.DEST/'parsed').glob('*.json')))
assert 0<n<len(jobs)
assert len(list((d.DEST/'events').glob('*/*/worker.stdout')))==n
assert not (d.DEST/'events'/f'{n:03d}').exists()
def identical(path,data):
    assert path.is_file() and path.read_bytes()==data
class GateReached(Exception):pass
with patch.object(d,'persist',identical),patch.object(d.b,'fresh',side_effect=AssertionError),\
     patch.object(d.b,'check',side_effect=GateReached) as gate,patch.object(d,'collect_one',wraps=d.collect_one) as calls:
    try:d.execute()
    except GateReached:pass
    else:raise AssertionError
    gate.assert_called_once_with("auth")
    assert [c.args[0] for c in calls.call_args_list]==list(range(n+1))
    assert calls.call_args_list[-1].args[1]==jobs[n]
print("offline replay passed",n,"next",jobs[n][0],n+1,"pending",len(jobs)-n)
