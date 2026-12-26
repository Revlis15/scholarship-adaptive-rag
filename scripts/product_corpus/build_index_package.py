"""UNSIGNED index package (manifest, allowlist payload, unchanged pipeline). No signing, no cloud I/O.
Usage: PYTHONPATH=<repo>/src python build_index_package.py <issued> <expires> <epoch>"""
import json,sys
from datetime import datetime
from product_catalog import *
from sarag.contracts.ids import canonical_json,sha256_hex
from sarag.jobs.gold_integration import integration_controls,manifest_bytes
from sarag.pipeline.config import PipelineConfig
cat,old=catalog(); out=R/'index_package'
manifest,_,payload=integration_controls(cat,issued_at=datetime.fromisoformat(sys.argv[1]),expires_at=datetime.fromisoformat(sys.argv[2]),epoch=int(sys.argv[3]))
pb=(OLD/'pipeline.json').read_bytes(); pipe=PipelineConfig.model_validate_json(pb)
binding=payload.binding.model_copy(update={'pipeline_config_hash':pipe.config_hash,'index_id':INDEX_ID})
payload=payload.model_copy(update={'allowlist_id':INDEX_ID+'-public','binding':binding})
mb=manifest_bytes(manifest); al=canonical_json(payload.model_dump(mode='json',by_alias=True,exclude_none=True))
for d in manifest.documents: assert sha256_hex(sanitized_bytes(d.document_id))==d.sha256,d.document_id
(out/'manifest.json').write_bytes(mb);(out/'allowlist-v2.unsigned.json').write_bytes(al);(out/'pipeline.json').write_bytes(pb)
assert sha256_hex(mb)==binding.manifest_sha256
new=[d.document_id for d in manifest.documents if d.document_id not in old]
p=dict(index_id=INDEX_ID,allowlist_id=INDEX_ID+'-public',snapshot_version=cat.snapshot_version,corpus_label=payload.corpus_label,namespace=payload.namespace,documents=len(manifest.documents),carried_over=len(old),new_documents=new,manifest_sha256=sha256_hex(mb),catalog_digest=cat.approval_digest,pipeline_config_hash=pipe.config_hash,pipeline_unchanged=pipe.config_hash==json.loads((OLD/'package.json').read_text())['pipeline_config_hash'],payload_sha256=sha256_hex(al),parsers=payload.parsers,issued_at=sys.argv[1],expires_at=sys.argv[2],epoch=int(sys.argv[3]),status='UNSIGNED_PENDING_OWNER_SIGNATURE')
(out/'package.json').write_text(json.dumps(p,indent=1),encoding='utf8'); print(json.dumps(p,indent=1))
