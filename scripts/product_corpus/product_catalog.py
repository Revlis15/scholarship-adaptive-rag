"""The candidate product catalog: the 79 served sources (same sanitized bytes, unchanged) + the refresh candidates.
Research release controls are only read. The product catalog has its own snapshot version and digest."""
import json,hashlib
from pathlib import Path
from sarag.adapters.gold import GoldBinding,GoldCatalog,ProgrammeCycle
from sarag.adapters.gold_release import HISTORICAL_V1,load_gold_catalogs,reconstruct_local_gold_marker
R=Path(__file__).resolve().parent.parent
X=R.parent/'SCHOLARLENS_CODEX_HANDOFF_20261123/local_execution_20261123'
FROZEN=X/'dataset_final_acceptance/frozen_evaluation/SL26-HISTORICAL-EVAL-FROZEN-V1'
RECEIPTS=X/'medallion_remediation/GOLD_SYNC_RECEIPTS.json'
OLD=R.parent/'ScholarLens-GCP-Product-Deploy-20261217/index_package'
SNAPSHOT='SL26-PRODUCT-ROLLING-20261224-R2'
INDEX_ID='sl-product-hust-rolling92-bgem3-v1'
def catalog():
    strict=load_gold_catalogs(FROZEN,reconstruct_local_gold_marker(RECEIPTS.read_bytes()),HISTORICAL_V1.marker_generation)['STRICT_VERIFIED']
    old={d['document_id']:d for d in json.loads((OLD/'manifest.json').read_bytes())['documents']}
    b={}
    for i,d in old.items():
        x=strict.bindings[i]; assert x.sha256==d['sha256']; b[i]=x
    reg=R/'SOURCE_CANDIDATE_REGISTER.json'
    for s in json.loads(reg.read_text(encoding='utf8'))['sources']:
        if s['decision']!='OWNER_APPROVED': continue
        assert s['source_id'] not in b
        # The gate vocabulary is fixed in code; these values take effect only through the owner's signature on the allowlist.
        b[s['source_id']]=GoldBinding(document_id=s['source_id'],edition=s['edition'],sha256=s['sanitized_sha256'],input_ref=f"sanitized-strict/{s['source_id']}.json",research_admission='APPROVED_INTERNAL',privacy='APPROVED_FOR_EXACT_SANITIZED_BYTES',publication='PENDING_SEPARATE',raw_sha256=s['raw_sha256'],raw_generation='product-refresh-20261224',original_mime=s['mime'],authority_url=s['url'],bytes=s['sanitized_bytes'],programme_cycles=(ProgrammeCycle(programme_id=s['programme'],cycle=s['cycle_label'],basis='DIRECT_OFFICIAL_NOTICE'),),published_at=s['published'],publisher_date_status='PUBLISHER_METADATA' if s['published'] else 'UNKNOWN')
    return GoldCatalog(SNAPSHOT,'STRICT_VERIFIED',hashlib.sha256(reg.read_bytes()).hexdigest(),{i:b[i] for i in sorted(b)},strict.snapshot_window,('2026-10-22','2026-12-24')),old
def sanitized_bytes(i):
    p=R/'sanitized'/f'{i}.json'
    return (p if p.exists() else FROZEN/'research_corpus/documents'/f'{i}.json').read_bytes()
