"""ELT job: RAW -> parsed -> QA -> chunks -> embeddings -> PostgreSQL/pgvector index.

Input is a source manifest under ``raw/manifests/`` that lists each document's object key,
SHA-256, MIME type and admission status, maintained by the corpus team, and the owner's signed
admission allowlist for the same configuration (``sarag.jobs.admission``, SEC9C-04):

    {"manifest_version": 1, "corpus_label": "...", "documents": [
        {"document_id": "HUST-001", "raw_key": "raw/hust/HUST-001.pdf", "sha256": "<64 hex>",
         "mime": "application/pdf", "admission": "ADMITTED", "title": "...", "url": "https://..."}]}

Guarantees:

* Admission first: a document is read, parsed or looked up in the parse cache only when the
  signed allowlist approves exactly its ID, object key, SHA-256, MIME type, edition, admission,
  privacy and parser for this corpus label. A denied document gets one EXCLUDED step with a reason
  code and nothing else: no read, no cache lookup, no document row. There is no RAW fallback.
* Inputs are read only (``raw_store`` may be a separate bucket), at most ``max_document_bytes``
  long, their bytes must match the approved SHA-256 and their content the approved MIME type, or
  the document fails before parsing.
* Every derived artifact is keyed by input hash + processing version (parser key, chunking
  hash, embedding model key), so a rerun reuses finished work and a failed run can simply be
  run again; artifacts are write-once.
* Documents whose parse fails QA are never chunked, embedded or indexed. The database refuses
  non-ADMITTED documents too.
* One JSON log line per step (Cloud Logging reads ``severity``); no document text is logged.
"""

from __future__ import annotations

import json
import sys
import time
from collections import Counter
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from sarag.adapters.blobstore import BlobStore
from sarag.adapters.parsers.html import HtmlParserAdapter
from sarag.adapters.parsers.pdf import PdfParserAdapter
from sarag.contracts.ids import content_id, sha256_hex
from sarag.domain.knowledge.ports import ParserAdapter
from sarag.jobs.admission import AdmissionDenied, VerifiedAllowlist
from sarag.pipeline.chunkers import Segment, make_chunker
from sarag.pipeline.config import PipelineConfig
from sarag.pipeline.embedding import TextEmbedder
from sarag.storage.postgres import RagRepository


class SourceDocument(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    document_id: str = Field(min_length=1, max_length=200)
    # The input object key (historical name): synthetic raw/ or a sanitized namespace. The
    # allowlist decides which one a configuration may read.
    raw_key: str = Field(
        pattern=r"^(?:raw|sanitized-strict|sanitized-extended)/[A-Za-z0-9][A-Za-z0-9._-]*"
        r"(?:/[A-Za-z0-9][A-Za-z0-9._-]*)*$",
        max_length=400,
    )
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    mime: str
    admission: str = Field(pattern=r"^(ADMITTED|PENDING|REJECTED|UNKNOWN)$")
    title: str | None = None
    url: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class SourceManifest(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    manifest_version: int = Field(1, ge=1, le=1)
    corpus_label: str | None = None
    documents: list[SourceDocument]


MAX_DOCUMENT_BYTES = 25 * 1024 * 1024


def content_matches(mime: str, data: bytes) -> bool:
    """A cheap sniff of the bytes against the approved MIME type, before any parser sees them."""
    if mime == "application/pdf":
        return data.startswith(b"%PDF-")
    if mime == "text/html":
        head = data[:4096]
        return b"\x00" not in head and not head.lstrip().startswith(b"%PDF")
    return False


def default_parsers() -> dict[str, ParserAdapter]:
    return {"application/pdf": PdfParserAdapter(), "text/html": HtmlParserAdapter()}


def parser_key(adapter: ParserAdapter) -> str:
    return content_id(
        "pipeline_parser",
        {
            "parser_id": adapter.parser_id,
            "parser_version": adapter.parser_version,
            "config_hash": adapter.config_hash,
        },
    )


def _log(severity: str, message: str, **fields: Any) -> None:
    print(
        json.dumps({"severity": severity, "message": message, **fields}, ensure_ascii=False),
        file=sys.stdout,
        flush=True,
    )


@dataclass
class EltResult:
    run_id: str
    status: str
    counts: dict[str, int]


class _DocFailure(Exception):
    def __init__(self, step: str, reason: str) -> None:
        super().__init__(reason)
        self.step = step
        self.reason = reason


def run_elt(
    *,
    store: BlobStore,
    raw_store: BlobStore | None = None,
    repo: RagRepository,
    manifest_key: str,
    config: PipelineConfig,
    embedder: TextEmbedder,
    index_id: str,
    allowlist: VerifiedAllowlist,
    parsers: Mapping[str, ParserAdapter] | None = None,
    log: Callable[..., None] = _log,
    max_document_bytes: int = MAX_DOCUMENT_BYTES,
) -> EltResult:
    parsers = parsers or default_parsers()
    raw = raw_store or store  # RAW may live in its own bucket; the job only reads it
    manifest_bytes = raw.read(manifest_key)
    manifest = SourceManifest.model_validate(json.loads(manifest_bytes))
    if manifest.corpus_label != allowlist.corpus_label:
        raise AdmissionDenied("DENY_CONFIG")  # the whole run, before any state is written
    chunker = make_chunker(config.chunking)
    chunking_hash = config.chunking.config_hash
    model_key = repo.register_model(config.embedding)
    repo.ensure_index(index_id, chunking_hash, model_key, manifest.corpus_label)
    run_id = repo.start_run(
        raw.uri(manifest_key), sha256_hex(manifest_bytes), config.config_hash, index_id
    )
    log(
        "INFO",
        "elt run started",
        run_id=str(run_id),
        documents=len(manifest.documents),
        index_id=index_id,
    )
    counts: Counter[str] = Counter()

    def step(doc: SourceDocument, name: str, status: str, **detail: Any) -> None:
        repo.step(run_id, doc.document_id, name, status, detail)
        counts[f"{name}:{status}"] += 1
        log(
            "ERROR" if status == "FAILED" else "INFO",
            f"{name} {status}",
            run_id=str(run_id),
            document_id=doc.document_id,
            step=name,
            status=status,
            **detail,
        )

    for doc in manifest.documents:
        current = "fetch"
        adapter = parsers.get(doc.mime)
        try:
            allowlist.check(
                document_id=doc.document_id,
                input_ref=doc.raw_key,
                sha256=doc.sha256,
                mime=doc.mime,
                admission=doc.admission,
                edition=doc.metadata.get("edition"),
                parser=parser_key(adapter) if adapter is not None else None,
            )
        except AdmissionDenied as denied:
            # Before any read, cache lookup or document row: only the reason code is recorded.
            step(doc, "fetch", "EXCLUDED", reason=denied.code)
            counts["documents:excluded"] += 1
            continue
        assert adapter is not None  # the allowlist binds a parser to every approved MIME type
        try:
            repo.upsert_document(
                {
                    "document_id": doc.document_id,
                    "sha256": doc.sha256,
                    "raw_uri": raw.uri(doc.raw_key),
                    "mime": doc.mime,
                    "admission": doc.admission,
                    "title": doc.title,
                    "url": doc.url,
                    "metadata": doc.metadata,
                }
            )
            pkey = parser_key(adapter)
            prior = repo.parsed(doc.sha256, pkey)

            # fetch + parse + QA (reused when this exact input was parsed by this exact parser)
            if prior is None:
                data = raw.read(doc.raw_key)  # exactly the approved key; no fallback
                if len(data) > max_document_bytes:
                    raise _DocFailure("fetch", "DENY_SIZE")
                if sha256_hex(data) != doc.sha256:
                    raise _DocFailure("fetch", "DENY_DIGEST")
                if not content_matches(doc.mime, data):
                    raise _DocFailure("fetch", "DENY_MIME")
                step(doc, "fetch", "DONE", bytes=len(data))
                current = "parse"
                extraction = adapter.extract(data, capture_ref=raw.uri(doc.raw_key))
                segments: list[dict[str, Any]] = [
                    {
                        "text": b.text,
                        "kind": b.kind.value.lower(),
                        "locator": b.locator.model_dump(mode="json"),
                        "section_path": b.section_path or [],
                    }
                    for b in extraction.blocks
                ]
                findings = [
                    {"code": f.code, "severity": f.severity.value} for f in extraction.findings
                ]
                parsed_key = f"parsed/{doc.sha256}/{pkey}.json"
                artifact = {
                    "source_sha256": doc.sha256,
                    "parser": {
                        "id": adapter.parser_id,
                        "version": adapter.parser_version,
                        "config_hash": adapter.config_hash,
                        "key": pkey,
                    },
                    "segments": segments,
                    "findings": findings,
                }
                store.write_once(
                    parsed_key,
                    json.dumps(artifact, ensure_ascii=False, sort_keys=True).encode("utf-8"),
                    "application/json",
                )
                step(doc, "parse", "DONE", segments=len(segments))
                current = "qa"
                problems = []
                if not segments or not any(s["text"].strip() for s in segments):
                    problems.append("NO_TEXT")
                problems += [f["code"] for f in findings if f["severity"] == "CRITICAL"]
                qa_status = "FAIL" if problems else "PASS"
                repo.record_parse(
                    doc.sha256,
                    pkey,
                    adapter.parser_id,
                    adapter.parser_version,
                    store.uri(parsed_key),
                    len(segments),
                    qa_status,
                    findings,
                )
                step(
                    doc,
                    "qa",
                    "DONE" if qa_status == "PASS" else "FAILED",
                    qa=qa_status,
                    problems=problems,
                )
                if qa_status == "FAIL":
                    counts["documents:qa_failed"] += 1
                    continue
            else:
                parsed_key = f"parsed/{doc.sha256}/{pkey}.json"
                step(doc, "parse", "REUSED")
                if prior[1] != "PASS":
                    step(doc, "qa", "FAILED", qa="FAIL", reused=True)
                    counts["documents:qa_failed"] += 1
                    continue

            current = "chunk"
            chunk_set_id = repo.chunk_set(doc.sha256, pkey, chunking_hash)
            if chunk_set_id is None:
                parsed = json.loads(store.read(parsed_key))
                segs = [
                    Segment(s["text"], s["locator"], s["kind"], tuple(s["section_path"]))
                    for s in parsed["segments"]
                ]
                chunks = chunker.chunk(doc.document_id, pkey, segs)
                chunk_set_id = content_id(
                    "pipeline_chunk_set",
                    {
                        "source_sha256": doc.sha256,
                        "parser_key": pkey,
                        "chunking_hash": chunking_hash,
                    },
                )
                curated_key = f"curated/chunks/{chunk_set_id}.jsonl"
                body = "".join(
                    json.dumps(c.to_json(), ensure_ascii=False, sort_keys=True) + "\n"
                    for c in chunks
                )
                store.write_once(curated_key, body.encode("utf-8"), "application/x-ndjson")
                repo.save_chunks(
                    chunk_set_id,
                    doc.document_id,
                    doc.sha256,
                    pkey,
                    chunking_hash,
                    config.chunking.strategy,
                    store.uri(curated_key),
                    chunks,
                )
                step(doc, "chunk", "DONE", chunks=len(chunks))
            else:
                step(doc, "chunk", "REUSED")

            current = "embed"
            missing = repo.missing_embeddings(chunk_set_id, model_key)
            if missing:
                started = time.perf_counter()
                vectors = embedder.embed_documents([c.text for c in missing])
                repo.save_embeddings(
                    model_key, zip((c.chunk_id for c in missing), vectors, strict=True)
                )
                step(
                    doc,
                    "embed",
                    "DONE",
                    vectors=len(missing),
                    ms=round((time.perf_counter() - started) * 1000),
                )
            else:
                step(doc, "embed", "REUSED")

            current = "index"
            added = repo.add_to_index(index_id, chunk_set_id, run_id)
            step(doc, "index", "DONE" if added else "REUSED")
            counts["documents:indexed"] += 1
        except _DocFailure as failure:
            step(doc, failure.step, "FAILED", reason=failure.reason)
            counts["documents:failed"] += 1
        except Exception as exc:  # one bad document must not stop the run
            # Only the exception type: messages may quote document text or connection details.
            step(doc, current, "FAILED", error=type(exc).__name__)
            counts["documents:failed"] += 1

    status = "SUCCEEDED" if not counts["documents:failed"] else "PARTIAL"
    repo.finish_run(run_id, status, dict(counts))
    log(
        "INFO" if status == "SUCCEEDED" else "WARNING",
        "elt run finished",
        run_id=str(run_id),
        status=status,
        counts=dict(counts),
    )
    return EltResult(str(run_id), status, dict(counts))
