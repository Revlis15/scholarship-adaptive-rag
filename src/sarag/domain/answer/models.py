"""M3 baseline answer contracts: PC01-shaped request/response, SC17 EvidenceAtom, SC30
CitationAnchor, and the context/LLM records between them.

V3.1 names ``EvidencePolarity`` and the AskResponse ``reason_code`` without defining them;
the shapes below are the M3 choices recorded in ``docs/CONTRACT_NOTES.md`` §(f). M3 is the
baseline: citations are checked to resolve to supplied evidence, but claims are not
semantically verified (PC19 claim verification is a later research milestone).
"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Literal

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    NonNegativeInt,
    PositiveFloat,
    PositiveInt,
    StringConstraints,
)

from sarag.contracts.ids import UUID4, NonEmptyStr, SHA256Hex, content_id
from sarag.contracts.locators import TypedLocator

_FROZEN = ConfigDict(frozen=True, extra="forbid")

MAX_QUESTION_CHARS = 1000


class AuthContext(BaseModel):
    """A principal established by verified authentication (never by the request body)."""

    model_config = _FROZEN

    principal_id: NonEmptyStr
    auth_method: NonEmptyStr  # e.g. "bff-assertion" (staging) or "cli-local" (sandbox CLI)


class AskRequest(BaseModel):
    """PC01 subset. The build, mode, profile and scope ceiling are resolved server-side;
    the client cannot select them (PC01, SC29)."""

    model_config = _FROZEN

    query: Annotated[str, StringConstraints(min_length=1, max_length=MAX_QUESTION_CHARS)]
    request_id: UUID4 | None = None


class AnswerAction(StrEnum):
    """SC21 actions. M3 never emits CLARIFY (no PC10 query framing yet)."""

    ANSWER = "ANSWER"
    CLARIFY = "CLARIFY"
    ABSTAIN = "ABSTAIN"


class AbstainReason(StrEnum):
    """Why a healthy pipeline withheld an answer (ER17/ER18), never an operational error."""

    NO_EVIDENCE = "NO_EVIDENCE"  # retrieval was healthy and returned nothing
    INSUFFICIENT_CONTEXT_BUDGET = "INSUFFICIENT_CONTEXT_BUDGET"
    MODEL_REPORTED_INSUFFICIENT = "MODEL_REPORTED_INSUFFICIENT"
    INVALID_CITATION = "INVALID_CITATION"  # cited an ID not in this request's context
    UNCITED_ANSWER = "UNCITED_ANSWER"


class EvidenceAtom(BaseModel):
    """SC17. ``polarity`` is always UNASSESSED in M3: no evidence-trust scoring yet."""

    model_config = _FROZEN

    evidence_id: UUID4
    build_id: SHA256Hex
    chunk_id: SHA256Hex
    source_variant_id: UUID4
    locator: TypedLocator
    polarity: Literal["UNASSESSED"] = "UNASSESSED"
    quoted_span: str
    scope_id: UUID4 | None = None


class ContextItem(BaseModel):
    """One evidence block as supplied to the model, with its prompt label."""

    model_config = _FROZEN

    label: NonEmptyStr  # "E1", "E2", ... in rank order
    atom: EvidenceAtom
    retrieval_rank: PositiveInt
    span_refs: tuple[TypedLocator, ...] = Field(min_length=1)
    allowed_scope_ids: tuple[UUID4, ...]
    tokens: NonNegativeInt
    truncated: bool


class ContextConfig(BaseModel):
    """Versioned context budget; tokens are counted by ``context.count_tokens``."""

    model_config = _FROZEN

    version: Literal["1"] = "1"
    token_counter: Literal["whitespace-v1"] = "whitespace-v1"
    max_items: PositiveInt = 6
    max_context_tokens: PositiveInt = 1200
    max_item_tokens: PositiveInt = 300
    min_item_tokens: PositiveInt = 8


class ContextPack(BaseModel):
    model_config = _FROZEN

    build_id: SHA256Hex
    items: tuple[ContextItem, ...]
    config: ContextConfig
    total_tokens: NonNegativeInt
    duplicates_dropped: NonNegativeInt
    budget_dropped: NonNegativeInt


class LLMSpec(BaseModel):
    model_config = _FROZEN

    provider: NonEmptyStr
    model_id: NonEmptyStr
    model_version: NonEmptyStr
    backend: Literal["TEST_DOUBLE", "REMOTE_PROVIDER", "LOCAL_MODEL"]


class GenerationConfig(BaseModel):
    model_config = _FROZEN

    prompt_version: Literal["baseline-grounded-v1"] = "baseline-grounded-v1"
    language: Literal["vi"] = "vi"
    max_output_tokens: PositiveInt = 400
    temperature: float = Field(0.0, ge=0.0, le=2.0)
    timeout_s: PositiveFloat = 20.0
    max_repairs: Literal[0, 1] = 1  # PC18: one draft and at most one repair

    @property
    def config_hash(self) -> str:
        return content_id("generation_config", self.model_dump(mode="json"))


class LLMRequest(BaseModel):
    model_config = _FROZEN

    system: str
    prompt: str
    max_output_tokens: PositiveInt
    temperature: float
    timeout_s: PositiveFloat
    json_schema: dict[str, object]


class LLMResponse(BaseModel):
    model_config = _FROZEN

    text: str
    model_id: NonEmptyStr
    finish_reason: str | None = None
    input_tokens: NonNegativeInt | None = None
    output_tokens: NonNegativeInt | None = None
    # Provider that produced this text when it can differ from the configured one (fallback).
    provider: str | None = None
    # Parts of the counts above, for cost accounting.
    cached_input_tokens: NonNegativeInt | None = None
    cache_write_tokens: NonNegativeInt | None = None
    reasoning_tokens: NonNegativeInt | None = None
    # Why the free provider answered instead of the paid one; None when it did not.
    fallback_reason: str | None = None
    # An earlier attempt of this request may have used tokens that are not counted here.
    usage_incomplete: bool = False


class CitationAnchor(BaseModel):
    """SC30, minted only for evidence that was supplied to the model in this request."""

    model_config = _FROZEN

    citation_id: UUID4
    request_trace_id: UUID4
    build_id: SHA256Hex
    chunk_id: SHA256Hex
    source_variant_id: UUID4
    locator: TypedLocator
    issued_at: AwareDatetime
    scope_id: UUID4 | None = None


class CitationView(BaseModel):
    """What the UI shows for one citation; the excerpt is the supplied evidence text."""

    model_config = _FROZEN

    label: NonEmptyStr
    anchor: CitationAnchor
    excerpt: str
    span_refs: tuple[TypedLocator, ...]


class TraceStep(BaseModel):
    model_config = _FROZEN

    component: NonEmptyStr
    elapsed_ms: float
    detail: dict[str, str | int | bool] = Field(default_factory=dict)


class AnswerDiagnostics(BaseModel):
    model_config = _FROZEN

    experiment: Literal["E00"] = "E00"
    benchmark: Literal["NON_BENCHMARK"] = "NON_BENCHMARK"
    pipeline: Literal["BASELINE_RAG_V1"] = "BASELINE_RAG_V1"
    citation_check: Literal["RESOLVES_TO_SUPPLIED_EVIDENCE"] = "RESOLVES_TO_SUPPLIED_EVIDENCE"
    claims_semantically_verified: Literal[False] = False
    retrieval_config_hash: SHA256Hex
    generation_config_hash: SHA256Hex
    prompt_sha256: SHA256Hex | None
    dense_backend: NonEmptyStr
    llm: LLMSpec
    hits: NonNegativeInt
    context_items: NonNegativeInt
    context_tokens: NonNegativeInt
    repairs: NonNegativeInt
    steps: tuple[TraceStep, ...]


class GroundedAnswer(BaseModel):
    """PC01 AskResponse shape plus the evidence the citations point to."""

    model_config = _FROZEN

    action: AnswerAction
    answer: str | None
    citations: tuple[CitationView, ...]
    evidence_ids: tuple[UUID4, ...]
    reason_code: AbstainReason | None
    trace_id: UUID4
    request_id: UUID4
    build_id: SHA256Hex
    diagnostics: AnswerDiagnostics
