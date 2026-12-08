"""Build unsigned, hashing-only Gold integration controls from a verified catalog."""

from datetime import datetime

from sarag.adapters.gold import GOLD_MIME, NAMESPACES, GoldCatalog
from sarag.adapters.parsers.gold_json import GoldJsonImporter
from sarag.contracts.ids import canonical_json, sha256_hex
from sarag.jobs.admission import SCHEMA, AllowlistEntry, AllowlistPayload, RunBinding
from sarag.jobs.elt import DocumentMetadata, SourceDocument, SourceManifest, parser_key
from sarag.pipeline.config import ChunkingConfig, PipelineConfig


def integration_controls(
    catalog: GoldCatalog, *, issued_at: datetime, expires_at: datetime, epoch: int
) -> tuple[SourceManifest, PipelineConfig, AllowlistPayload]:
    cohort = NAMESPACES[catalog.configuration]
    parser = GoldJsonImporter(catalog)
    manifest = SourceManifest(
        corpus_label=catalog.elt_corpus_label,
        documents=[
            SourceDocument(
                document_id=doc.document_id,
                raw_key=doc.input_ref,
                sha256=doc.sha256,
                mime=doc.mime,
                admission="ADMITTED",
                url=doc.authority_url,
                metadata=DocumentMetadata(
                    edition=doc.edition,
                    raw_sha256=doc.raw_sha256,
                    generation=doc.raw_generation,
                    configurations=[catalog.configuration],
                    gold=parser.identity(doc),
                ),
            )
            for doc in (
                catalog.authorize(catalog.request(document_id))
                for document_id in sorted(catalog.bindings)
            )
        ],
    )
    config = PipelineConfig(
        pipeline_id=f"gold-local-hashing-integration-v1-{cohort}",
        chunking=ChunkingConfig(strategy="section_aware", size_chars=1200, overlap_chars=150),
    )
    index_id = f"gold-historical-v1-local-hashing-{cohort}"
    payload = AllowlistPayload(
        schema_=SCHEMA,
        allowlist_id=f"local-hashing-integration-{catalog.elt_corpus_label}",
        corpus_label=catalog.elt_corpus_label,
        corpus_class="research",
        namespace=f"{cohort}/",
        approval_epoch=epoch,
        issued_at=issued_at,
        expires_at=expires_at,
        binding=RunBinding(
            manifest_key=f"{cohort}/manifest.json",
            manifest_sha256=sha256_hex(manifest_bytes(manifest)),
            pipeline_config_hash=config.config_hash,
            index_id=index_id,
        ),
        parsers={GOLD_MIME: parser_key(parser)},
        entries=[
            AllowlistEntry(
                document_id=doc.document_id,
                input_ref=doc.raw_key,
                sha256=doc.sha256,
                mime=doc.mime,
                edition=doc.metadata.edition,
                admission="ADMITTED",
                privacy="APPROVED",
            )
            for doc in manifest.documents
        ],
    )
    return manifest, config, payload


def manifest_bytes(manifest: SourceManifest) -> bytes:
    return canonical_json(manifest.model_dump(mode="json", exclude_none=True))
