"""ELT job: input -> validated -> parsed/imported -> QA -> chunks -> embeddings -> sealed index.

Input is a source manifest under ``raw/manifests/`` that lists each document's object key,
SHA-256, MIME type and admission status, maintained by the corpus team, and the owner's signed
admission allowlist for the same configuration, manifest, pipeline build and index
(``sarag.jobs.admission``, SEC9C-04, C1, C6):

    {"manifest_version": 1, "corpus_label": "...", "documents": [
        {"document_id": "HUST-001", "raw_key": "sanitized-strict/HUST-001.json",
         "sha256": "<64 hex>", "mime": "application/json", "admission": "ADMITTED",
         "title": "...", "url": "https://...", "metadata": {"edition": "..."}}]}

Stages (each one testable on its own):

1. **Run admission**, no document I/O: the manifest must parse into the closed schema, and the
   allowlist must approve exactly this configuration, manifest digest, pipeline build and index;
   a remote embedder needs its own signed approval. The index is created BUILDING under that
   binding, or must already carry exactly it (C1).
2. **Per document**, in order: the approval policy is re-read (revocation, expiry, C6); the
   signed entry must match (otherwise one EXCLUDED step, no read, no cache lookup, no row); the
   exact approved key is read with a size bound, without any fallback; size, SHA-256 and MIME
   sniff are checked on the bytes just read, before any cache is consulted, so a drifted object
   with a warm cache still fails (C3). A sanitized JSON document is imported with its lineage and
   locators validated; a PDF/HTML document is parsed, or its cached parse artifact is reused only
   when the artifact's own SHA-256 matches the recorded one. Only then is the document row
   written. Chunks are reused only for exactly this document edition (C3).
3. **Commit**: only a run without failures and with the approval still in force seals the index,
   adding the whole member set and its digest in one transaction (C1, C6). A partial run commits
   nothing, so no partial index is ever servable; rerun it. A revoked approval stops the run and
   quarantines the index; an expired one stops the run.

Every derived artifact is keyed by input hash + processing version and written once, so a rerun
reuses finished work. One JSON log line per step (Cloud Logging reads ``severity``); no document
text is logged.
"""

from __future__ import annotations

import json
import sys
import time
from collections import Counter
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from sarag.adapters.blobstore import BlobConflict, BlobStore, ObjectTooLarge
from sarag.adapters.gold import GOLD_MIME, NAMESPACES, GoldDenied
from sarag.adapters.parsers.gold_json import GoldEltInputStore, GoldJsonImporter
from sarag.adapters.parsers.html import HtmlParserAdapter
from sarag.adapters.parsers.pdf import PdfParserAdapter
from sarag.adapters.parsers.sanitized_json import SanitizedJsonImporter, SanitizedRejected
from sarag.contracts.gold_locators import GoldCitationIdentity
from sarag.contracts.ids import content_id, sha256_hex
from sarag.domain.knowledge.ports import ParserAdapter, TransientExtractionError
from sarag.jobs.admission import AdmissionDenied, ApprovalPolicy, VerifiedAllowlist
from sarag.pipeline.chunkers import Segment, make_chunker
from sarag.pipeline.config import PipelineConfig
from sarag.pipeline.embedding import HashingEmbedder, LocalModelEmbedder, TextEmbedder
from sarag.storage.postgres import DocumentConflict, IndexConflict, RagRepository


class DocumentMetadata(BaseModel):
    """Closed: lineage and scope only. Evaluation data (questions, Ground Truth, QREL) and free
    fields have no place in a loader manifest (DENY_MANIFEST_FIELDS)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    edition: str | None = Field(default=None, max_length=200)
    programme_id: str | None = Field(default=None, max_length=80)
    tier: str | None = Field(default=None, max_length=40)
    cycle: str | None = Field(default=None, max_length=80)
    language: str | None = Field(default=None, max_length=20)
    synthetic: bool | None = None
    raw_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    generation: str | None = Field(default=None, max_length=40)
    configurations: list[str] | None = Field(default=None, max_length=10)
    gold: GoldCitationIdentity | None = None


class SourceDocument(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    document_id: str = Field(min_length=1, max_length=200)
    # The input object key (historical name): a synthetic raw/ fixture or a sanitized namespace.
    # The allowlist decides which one a configuration may read.
    raw_key: str = Field(
        pattern=r"^(?:raw|sanitized-strict|sanitized-extended)/[A-Za-z0-9][A-Za-z0-9._-]*"
        r"(?:/[A-Za-z0-9][A-Za-z0-9._-]*)*$",
        max_length=400,
    )
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    mime: str = Field(min_length=1, max_length=100)
    admission: str = Field(pattern=r"^(ADMITTED|PENDING|REJECTED|UNKNOWN)$")
    title: str | None = Field(default=None, max_length=500)
    url: str | None = Field(default=None, max_length=2000)
    metadata: DocumentMetadata = Field(default_factory=DocumentMetadata)


class SourceManifest(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    manifest_version: int = Field(1, ge=1, le=1)
    corpus_label: str | None = None
    documents: list[SourceDocument] = Field(max_length=20_000)


MAX_DOCUMENT_BYTES = 25 * 1024 * 1024
MAX_MANIFEST_BYTES = 4 * 1024 * 1024


def content_matches(mime: str, data: bytes) -> bool:
    """A cheap sniff of the bytes against the approved MIME type, before any parser sees them."""
    if mime == "application/pdf":
        return data.startswith(b"%PDF-")
    if mime == "text/html":
        head = data[:4096]
        return b"\x00" not in head and not head.lstrip().startswith(b"%PDF")
    if mime == "application/json":
        return SanitizedJsonImporter().sniff(data)
    return False


def default_parsers() -> dict[str, Any]:
    return {
        "application/pdf": PdfParserAdapter(),
        "text/html": HtmlParserAdapter(),
        "application/json": SanitizedJsonImporter(),
    }


def parser_key(adapter: ParserAdapter | SanitizedJsonImporter | GoldJsonImporter) -> str:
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
    index_state: str | None = None  # SEALED, REUSED, or None when nothing was committed
    stopped: str | None = None  # the policy code that stopped the run


class _DocFailure(Exception):
    def __init__(self, step: str, reason: str) -> None:
        super().__init__(reason)
        self.step = step
        self.reason = reason


def _is_missing(error: Exception) -> bool:
    return isinstance(error, FileNotFoundError) or type(error).__name__ == "NotFound"


def read_bounded(store: BlobStore, key: str, limit: int) -> bytes:
    """Exactly ``key``, at most ``limit`` bytes (streamed when the store supports it)."""
    bounded = getattr(store, "read_bounded", None)
    try:
        data: bytes = bounded(key, limit) if bounded is not None else store.read(key)
    except ObjectTooLarge:
        raise _DocFailure("fetch", "DENY_SIZE") from None
    if len(data) > limit:
        raise _DocFailure("fetch", "DENY_SIZE")
    return data


@dataclass
class _EmbeddingLedger:
    """C5: what a remote embedder may still receive in this run (signed in the allowlist)."""

    max_texts: int
    max_chars: int
    texts: int = 0
    chars: int = 0

    def spend(self, texts: list[str]) -> None:
        chars = sum(len(t) for t in texts)
        if self.texts + len(texts) > self.max_texts or self.chars + chars > self.max_chars:
            raise AdmissionDenied("DENY_EMBEDDING_BUDGET")
        self.texts += len(texts)
        self.chars += chars


@dataclass
class _Run:
    """State of one run shared by the stages."""

    run_id: Any
    counts: Counter[str] = field(default_factory=Counter)
    members: dict[str, str] = field(default_factory=dict)  # document_id -> chunk_set_id


def _admit_run(
    raw: BlobStore,
    manifest_key: str,
    config: PipelineConfig,
    embedder: TextEmbedder,
    index_id: str,
    allowlist: VerifiedAllowlist,
) -> tuple[SourceManifest, str, _EmbeddingLedger | None]:
    """Stage 1: everything about the run that can be refused before any state is written."""
    # Check the requested object key and build before opening the manifest. The
    # actual manifest bytes and corpus label are checked separately after read.
    allowlist.check_run(
        manifest_key=manifest_key,
        manifest_sha256=allowlist.payload.binding.manifest_sha256,
        corpus_label=allowlist.corpus_label,
        pipeline_config_hash=config.config_hash,
        index_id=index_id,
    )
    try:
        manifest_bytes = read_bounded(raw, manifest_key, MAX_MANIFEST_BYTES)
        manifest = SourceManifest.model_validate_json(manifest_bytes)
    except (ValidationError, ValueError, _DocFailure):
        raise AdmissionDenied("DENY_MANIFEST_FIELDS") from None
    manifest_sha = sha256_hex(manifest_bytes)
    allowlist.check_run(
        manifest_key=manifest_key,
        manifest_sha256=manifest_sha,
        corpus_label=manifest.corpus_label,
        pipeline_config_hash=config.config_hash,
        index_id=index_id,
    )
    ledger = None
    if getattr(embedder, "remote", False):
        approval = allowlist.payload.remote_embedding
        if (
            approval is None
            or approval.provider != config.embedding.provider
            or approval.model_id != config.embedding.model_id
            or approval.destination != getattr(embedder, "destination", None)
        ):
            raise AdmissionDenied("DENY_REMOTE_EMBEDDING")
        ledger = _EmbeddingLedger(approval.max_texts, approval.max_chars)
    return manifest, manifest_sha, ledger


def _validate_gold_run(
    gold: GoldJsonImporter,
    manifest: SourceManifest,
    config: PipelineConfig,
    embedder: TextEmbedder,
    allowlist: VerifiedAllowlist,
) -> None:
    """Validate the complete catalog and each binding before writing any run state."""
    catalog = gold.catalog
    expected_embedder = {
        "hashing_test": HashingEmbedder,
        "sentence_transformers": LocalModelEmbedder,
    }.get(config.embedding.provider)
    if (
        type(embedder) is not expected_embedder
        or embedder.config != config.embedding
        or config.generation.provider != "none"
        or allowlist.payload.remote_embedding is not None
        or allowlist.payload.corpus_class != "research"
        or allowlist.corpus_label != catalog.elt_corpus_label
        or allowlist.payload.namespace != NAMESPACES[catalog.configuration] + "/"
        or len(manifest.documents) != len(catalog.bindings)
        or {doc.document_id for doc in manifest.documents} != set(catalog.bindings)
        or {entry.document_id for entry in allowlist.payload.entries} != set(catalog.bindings)
    ):
        raise AdmissionDenied("DENY_GOLD_RUN")
    for doc in manifest.documents:
        allowlist.check(
            document_id=doc.document_id,
            input_ref=doc.raw_key,
            sha256=doc.sha256,
            mime=doc.mime,
            admission=doc.admission,
            edition=doc.metadata.edition,
            parser=parser_key(gold),
        )
        if doc.mime != GOLD_MIME or doc.metadata.gold is None:
            raise AdmissionDenied("DENY_GOLD_RUN")
        try:
            gold.check_document(
                doc.document_id,
                doc.metadata.edition,
                doc.sha256,
                doc.raw_key,
                doc.metadata.gold.model_dump(mode="json"),
            )
        except GoldDenied as denied:
            raise AdmissionDenied(denied.code) from None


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
    policy: ApprovalPolicy | None = None,
    parsers: Mapping[str, Any] | None = None,
    log: Callable[..., None] = _log,
    max_document_bytes: int = MAX_DOCUMENT_BYTES,
) -> EltResult:
    parsers = parsers or default_parsers()
    raw = raw_store or store  # the input may live in its own bucket; the job only reads it
    gold = parsers.get(GOLD_MIME)
    if isinstance(gold, GoldJsonImporter) and (
        not isinstance(raw, GoldEltInputStore) or raw is store or raw.catalog != gold.catalog
    ):
        raise AdmissionDenied("DENY_GOLD_STORE")
    policy = policy or ApprovalPolicy(allowlist, source=repo)
    policy.assert_active()
    manifest, manifest_sha, ledger = _admit_run(
        raw, manifest_key, config, embedder, index_id, allowlist
    )
    if isinstance(gold, GoldJsonImporter):
        _validate_gold_run(gold, manifest, config, embedder, allowlist)
    policy.assert_active()
    chunker = make_chunker(config.chunking)
    chunking_hash = config.chunking.config_hash
    model_key = repo.register_model(config.embedding)
    try:
        binding_sha = repo.ensure_index(
            index_id, chunking_hash, model_key, manifest.corpus_label, allowlist.binding_record()
        )
    except IndexConflict as conflict:
        raise AdmissionDenied(f"DENY_{conflict.code}") from None
    run = _Run(repo.start_run(raw.uri(manifest_key), manifest_sha, config.config_hash, index_id))
    log(
        "INFO",
        "elt run started",
        run_id=str(run.run_id),
        documents=len(manifest.documents),
        index_id=index_id,
    )

    def step(doc: SourceDocument, name: str, status: str, **detail: Any) -> None:
        repo.step(run.run_id, doc.document_id, name, status, detail)
        run.counts[f"{name}:{status}"] += 1
        log(
            "ERROR" if status == "FAILED" else "INFO",
            f"{name} {status}",
            run_id=str(run.run_id),
            document_id=doc.document_id,
            step=name,
            status=status,
            **detail,
        )

    stopped: str | None = None
    for doc in manifest.documents:
        try:
            policy.assert_active()  # C6: before every read, with the revocations as committed now
        except AdmissionDenied as denied:
            stopped = denied.code
            break
        adapter = parsers.get(doc.mime)
        edition = doc.metadata.edition
        try:
            allowlist.check(
                document_id=doc.document_id,
                input_ref=doc.raw_key,
                sha256=doc.sha256,
                mime=doc.mime,
                admission=doc.admission,
                edition=edition,
                parser=parser_key(adapter) if adapter is not None else None,
            )
        except AdmissionDenied as denied:
            # Before any read, cache lookup or document row: only the reason code is recorded.
            step(doc, "fetch", "EXCLUDED", reason=denied.code)
            run.counts["documents:excluded"] += 1
            continue
        if adapter is None:
            raise AssertionError()  # the allowlist binds a parser to every approved MIME type
        current = "fetch"
        try:
            data = _fetch(raw, doc, max_document_bytes)
            policy.assert_active()  # the store read may have outlived approval
            step(doc, "fetch", "DONE", bytes=len(data))
            current = "parse"
            pkey = parser_key(adapter)
            segments, problems, reused = _parse(
                store, repo, doc, adapter, pkey, data, raw.uri(doc.raw_key), policy
            )
            policy.assert_active()
            # Only validated bytes create or refresh the document row (C3).
            repo.upsert_document(
                {
                    "document_id": doc.document_id,
                    "sha256": doc.sha256,
                    "raw_uri": raw.uri(doc.raw_key),
                    "mime": doc.mime,
                    "admission": doc.admission,
                    "title": doc.title,
                    "url": doc.url,
                    "metadata": doc.metadata.model_dump(mode="json", exclude_none=True),
                }
            )
            current = "qa"
            if reused:
                step(doc, "parse", "REUSED")
            else:
                step(doc, "parse", "DONE", segments=len(segments))
            step(
                doc,
                "qa",
                "FAILED" if problems else "DONE",
                qa="FAIL" if problems else "PASS",
                problems=problems,
            )
            if problems:
                run.counts["documents:qa_failed"] += 1
                continue

            current = "chunk"
            chunk_set_id = repo.chunk_set(doc.document_id, doc.sha256, pkey, chunking_hash, edition)
            if chunk_set_id is None:
                segs = [
                    Segment(
                        s["text"],
                        s["locator"],
                        s["kind"],
                        tuple(s["section_path"]),
                        tuple(s.get("source_locators") or ()),
                    )
                    for s in segments
                ]
                chunks = chunker.chunk(doc.document_id, pkey, segs)
                chunk_set_id = content_id(
                    "pipeline_chunk_set",
                    {
                        "document_id": doc.document_id,
                        "edition": edition,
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
                    edition,
                )
                step(doc, "chunk", "DONE", chunks=len(chunks))
            else:
                step(doc, "chunk", "REUSED")

            current = "embed"
            missing = repo.missing_embeddings(chunk_set_id, model_key)
            if missing:
                texts = [c.text for c in missing]
                if ledger is not None:
                    ledger.spend(texts)  # before the call: an exhausted budget sends nothing
                policy.assert_active()  # an approval check before fetch does not cover embedding
                started = time.perf_counter()
                vectors = embedder.embed_documents(texts)
                policy.assert_active()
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
            run.members[doc.document_id] = chunk_set_id
        except AdmissionDenied as denied:  # the embedding budget: stop, nothing more is sent
            stopped = denied.code
            break
        except _DocFailure as failure:
            step(doc, failure.step, "FAILED", reason=failure.reason)
            run.counts["documents:failed"] += 1
        except DocumentConflict:
            step(doc, current, "FAILED", reason="DOCUMENT_EDITION_CONFLICT")
            run.counts["documents:failed"] += 1
        except Exception as exc:  # one bad document must not stop the run
            # Only the exception type: messages may quote document text or connection details.
            step(doc, current, "FAILED", error=type(exc).__name__)
            run.counts["documents:failed"] += 1

    index_state = None
    if stopped is None and not run.counts["documents:failed"]:
        index_state, stopped = _commit(repo, index_id, binding_sha, run, policy, step, manifest)
    if stopped == "DENY_REVOKED":
        repo.quarantine_index(index_id)
    if stopped is not None:
        run.counts[f"run:stopped:{stopped}"] += 1
        status = "FAILED"
    elif run.counts["documents:failed"]:
        status = "PARTIAL"
    else:
        status = "SUCCEEDED"
    repo.finish_run(run.run_id, status, dict(run.counts))
    log(
        "INFO" if status == "SUCCEEDED" else "WARNING",
        "elt run finished",
        run_id=str(run.run_id),
        status=status,
        index=index_state or "NOT_COMMITTED",
        stopped=stopped,
        counts=dict(run.counts),
    )
    return EltResult(str(run.run_id), status, dict(run.counts), index_state, stopped)


def _fetch(raw: BlobStore, doc: SourceDocument, limit: int) -> bytes:
    """Exactly the approved key; a missing object is never replaced by another key (no RAW
    fallback). Size, digest and content type are checked on these bytes, before any cache."""
    try:
        data = read_bounded(raw, doc.raw_key, limit)
    except _DocFailure:
        raise
    except Exception as error:
        if _is_missing(error):
            raise _DocFailure("fetch", "DENY_NO_FALLBACK") from None
        raise _DocFailure("fetch", f"FETCH_FAILED:{type(error).__name__}") from None
    if sha256_hex(data) != doc.sha256:
        raise _DocFailure("fetch", "DENY_DIGEST")
    if not content_matches(doc.mime, data):
        raise _DocFailure("fetch", "DENY_MIME")
    return data


def _parse(
    store: BlobStore,
    repo: RagRepository,
    doc: SourceDocument,
    adapter: Any,
    pkey: str,
    data: bytes,
    capture_ref: str,
    policy: ApprovalPolicy,
) -> tuple[list[dict[str, Any]], list[str], bool]:
    """Segments of the validated bytes, their QA problems, and whether a verified cached parse
    was reused. A cached artifact is reused only if its own digest and its lineage match;
    otherwise the document fails (a tampered cache is reported, never repaired silently)."""
    parsed_key = f"parsed/{doc.sha256}/{pkey}.json"
    if isinstance(adapter, GoldJsonImporter):
        try:
            segments = adapter.import_segments(data, doc.document_id)
        except GoldDenied as denied:
            raise _DocFailure("parse", denied.code) from None
        except ValidationError:
            raise _DocFailure("parse", "DENY_LOCATOR") from None
        findings: list[dict[str, Any]] = []
    elif isinstance(adapter, SanitizedJsonImporter):
        try:
            segments = adapter.import_segments(
                data,
                document_id=doc.document_id,
                edition=doc.metadata.edition,
                capture_ref=capture_ref,
            )
        except SanitizedRejected as rejected:
            raise _DocFailure("parse", rejected.code) from None
        findings = []
    else:
        prior = repo.parsed(doc.sha256, pkey)
        if prior is not None and prior[2] is not None:
            artifact_bytes = store.read(parsed_key)
            if sha256_hex(artifact_bytes) != prior[2]:
                raise _DocFailure("parse", "ARTIFACT_INTEGRITY")
            artifact = json.loads(artifact_bytes)
            if artifact.get("source_sha256") != doc.sha256 or artifact["parser"]["key"] != pkey:
                raise _DocFailure("parse", "ARTIFACT_LINEAGE")
            problems = [] if prior[1] == "PASS" else ["QA_FAILED_BEFORE"]
            return artifact["segments"], problems, True
        try:
            extraction = adapter.extract(data, capture_ref=capture_ref)
        except TransientExtractionError:
            raise  # infrastructure: the document fails and the run is not committed
        except Exception:
            # V32-03: any other parser exception is a deterministic PARSE_FAILED, a QA outcome of
            # these bytes (recorded, never indexed), like a CRITICAL finding.
            segments = []
            findings = [{"code": "PARSE_FAILED", "severity": "CRITICAL"}]
        else:
            segments = [
                {
                    "text": b.text,
                    "kind": b.kind.value.lower(),
                    "locator": b.locator.model_dump(mode="json"),
                    "section_path": b.section_path or [],
                }
                for b in extraction.blocks
            ]
            findings = [{"code": f.code, "severity": f.severity.value} for f in extraction.findings]
    policy.assert_active()  # do not materialize a parse that completed after approval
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
    body = json.dumps(artifact, ensure_ascii=False, sort_keys=True).encode("utf-8")
    try:
        store.write_once(parsed_key, body, "application/json")
    except BlobConflict:  # another artifact under this key: tampered or not this parser's output
        raise _DocFailure("parse", "ARTIFACT_INTEGRITY") from None
    problems = []
    if not segments or not any(s["text"].strip() for s in segments):
        problems.append("NO_TEXT")
    problems += [f["code"] for f in findings if f["severity"] == "CRITICAL"]
    repo.record_parse(
        doc.sha256,
        pkey,
        adapter.parser_id,
        adapter.parser_version,
        store.uri(parsed_key),
        len(segments),
        "FAIL" if problems else "PASS",
        findings,
        sha256_hex(body),
    )
    return segments, problems, False


def _commit(
    repo: RagRepository,
    index_id: str,
    binding_sha: str,
    run: _Run,
    policy: ApprovalPolicy,
    step: Callable[..., None],
    manifest: SourceManifest,
) -> tuple[str | None, str | None]:
    """Stage 3: seal the member set under the approval still in force. (state, stop code)."""
    try:
        state = repo.commit_index(
            index_id, binding_sha, list(run.members.values()), run.run_id, policy.assert_active
        )
    except AdmissionDenied as denied:
        return None, denied.code
    except IndexConflict as conflict:
        return None, conflict.code
    for doc in manifest.documents:
        if doc.document_id in run.members:
            step(doc, "index", "DONE" if state == "SEALED" else "REUSED")
            run.counts["documents:indexed"] += 1
    run.counts[f"index:{state}"] += 1
    return state, None
