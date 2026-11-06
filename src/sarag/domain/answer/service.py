"""M3 baseline RAG: question -> M2B hybrid retrieval -> context -> LLMPort -> cited answer.

Outcome classes are kept apart (ER17-ER19, SC21):

* operational failures raise typed errors - retrieval gates (AUTH_DENIED, INDEX_STALE,
  RETRIEVER_UNAVAILABLE, ...) and model failures (UPSTREAM_TIMEOUT, MODEL_PROVIDER_ERROR,
  OUTPUT_SCHEMA_INVALID after the one allowed repair);
* a healthy pipeline that cannot ground an answer returns ABSTAIN with a reason;
* ANSWER is returned only when the model cited at least one label and every label it used
  is evidence supplied in this request's context. Citations are minted from those context
  items only, so an ID from another request, user or build can never become a citation.

Claims are not semantically verified against the evidence (PC19 is a later milestone):
``diagnostics.claims_semantically_verified`` is always False.
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Callable, Collection
from datetime import UTC, datetime
from typing import Any, Protocol

from pydantic import ValidationError

from sarag.contracts.errors import ContractError, ErrorCode
from sarag.domain.answer import prompt as prompts
from sarag.domain.answer.context import assemble
from sarag.domain.answer.llm import LLMPort, LLMProviderError, LLMTimeoutError
from sarag.domain.answer.models import (
    AbstainReason,
    AnswerAction,
    AnswerDiagnostics,
    AskRequest,
    AuthContext,
    CitationAnchor,
    CitationView,
    ContextConfig,
    ContextPack,
    GenerationConfig,
    GroundedAnswer,
    LLMRequest,
    TraceStep,
)
from sarag.domain.knowledge.contacts import mask_person_contacts
from sarag.domain.retrieval.models import RetrievalHit, RetrievalResult
from sarag.domain.retrieval.service import BaselineHybridRetriever


class AnswerRetriever(Protocol):
    def search(self, request: Any) -> RetrievalResult: ...


class BaselineAnswerService:
    def __init__(
        self,
        retriever: BaselineHybridRetriever | AnswerRetriever,
        serving_build: Callable[[], str],
        llm: LLMPort,
        *,
        context: ContextConfig | None = None,
        generation: GenerationConfig | None = None,
        clock: Callable[[], float] = time.perf_counter,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
        disclosed: Callable[[RetrievalHit], Collection[str]] | None = None,
    ) -> None:
        self._retriever = retriever
        self._serving_build = serving_build  # server-side: the client never picks a build
        self._llm = llm
        self._context = context or ContextConfig()
        self._generation = generation or GenerationConfig()
        self._clock = clock
        self._now = now
        self._disclosed = disclosed

    @property
    def llm_spec(self) -> Any:
        return self._llm.spec

    def ask(self, request: AskRequest | dict[str, Any], auth: AuthContext) -> GroundedAnswer:
        request = _validated(request)
        trace_id = uuid.uuid4()
        request_id = request.request_id or uuid.uuid4()
        steps: list[TraceStep] = []
        allowed: frozenset[str] = frozenset()
        build_id = self._serving_build()

        mark = self._clock()
        retrieval = self._retriever.search(
            {"query": request.query, "principal_id": auth.principal_id, "build_id": build_id}
        )  # typed retrieval failures propagate: they are system errors, never ABSTAIN
        steps.append(self._step("retrieval", mark, hits=len(retrieval.hits)))

        def finish(
            action: AnswerAction,
            *,
            answer: str | None = None,
            reason: AbstainReason | None = None,
            context: ContextPack | None = None,
            cited: list[str] | None = None,
            prompt_sha: str | None = None,
            repairs: int = 0,
        ) -> GroundedAnswer:
            items = {i.label: i for i in context.items} if context else {}
            issued = self._now()
            citations = tuple(
                CitationView(
                    label=label,
                    anchor=CitationAnchor(
                        citation_id=uuid.uuid4(),
                        request_trace_id=trace_id,
                        build_id=items[label].atom.build_id,
                        chunk_id=items[label].atom.chunk_id,
                        source_variant_id=items[label].atom.source_variant_id,
                        locator=items[label].atom.locator,
                        issued_at=issued,
                        scope_id=items[label].atom.scope_id,
                    ),
                    excerpt=items[label].atom.quoted_span,
                    span_refs=items[label].span_refs,
                )
                for label in (cited or [])
            )
            return GroundedAnswer(
                action=action,
                answer=mask_person_contacts(answer, disclosed=allowed)
                if answer is not None
                else None,
                citations=citations,
                evidence_ids=tuple(i.atom.evidence_id for i in context.items) if context else (),
                reason_code=reason,
                trace_id=trace_id,
                request_id=request_id,
                build_id=retrieval.plan.build_id,
                diagnostics=self._diagnostics(retrieval, context, prompt_sha, repairs, steps),
            )

        if not retrieval.hits:
            return finish(AnswerAction.ABSTAIN, reason=AbstainReason.NO_EVIDENCE)
        mark = self._clock()
        context = assemble(retrieval, self._context, self._disclosed)
        if self._disclosed is not None:
            supplied = {i.atom.chunk_id for i in context.items}
            allowed = frozenset(
                address
                for hit in retrieval.hits
                if hit.chunk_id in supplied
                for address in self._disclosed(hit)
            )
        steps.append(self._step("context", mark, items=len(context.items)))
        if not context.items:
            return finish(
                AnswerAction.ABSTAIN,
                reason=AbstainReason.INSUFFICIENT_CONTEXT_BUDGET,
                context=context,
            )

        labels = {i.label for i in context.items}
        reason: AbstainReason | None = None
        for attempt in range(self._generation.max_repairs + 1):
            rendered = mask_person_contacts(
                prompts.render(request.query, context, repair=attempt > 0), disclosed=allowed
            )
            prompt_sha = prompts.prompt_sha256(prompts.SYSTEM_PROMPT, rendered)
            mark = self._clock()
            text = self._generate(rendered, allowed)
            steps.append(self._step("generation", mark, attempt=attempt))
            last = attempt == self._generation.max_repairs
            try:
                parsed = prompts.parse(text)
            except ContractError:
                if last:
                    raise  # OUTPUT_SCHEMA_INVALID after the one allowed repair (ER19)
                continue
            if parsed.insufficient:
                return finish(
                    AnswerAction.ABSTAIN,
                    reason=AbstainReason.MODEL_REPORTED_INSUFFICIENT,
                    context=context,
                    prompt_sha=prompt_sha,
                    repairs=attempt,
                )
            used = list(dict.fromkeys([*parsed.citations, *_inline(parsed.answer)]))
            if not parsed.answer or not used:
                reason = AbstainReason.UNCITED_ANSWER
            elif any(not prompts.LABEL.fullmatch(c) or c not in labels for c in used):
                reason = AbstainReason.INVALID_CITATION  # fabricated or foreign ID
            else:
                return finish(
                    AnswerAction.ANSWER,
                    answer=parsed.answer,
                    context=context,
                    cited=used,
                    prompt_sha=prompt_sha,
                    repairs=attempt,
                )
            if last:
                return finish(
                    AnswerAction.ABSTAIN,
                    reason=reason,
                    context=context,
                    prompt_sha=prompt_sha,
                    repairs=attempt,
                )
        raise AssertionError("unreachable")  # pragma: no cover

    def _generate(self, rendered: str, disclosed: frozenset[str]) -> str:
        request = LLMRequest(
            system=prompts.SYSTEM_PROMPT,
            prompt=rendered,
            max_output_tokens=self._generation.max_output_tokens,
            temperature=self._generation.temperature,
            timeout_s=self._generation.timeout_s,
            json_schema=prompts.RESPONSE_SCHEMA,
            disclosed_contacts=tuple(sorted(disclosed)),
        )
        try:
            return self._llm.generate(request).text
        except LLMTimeoutError:
            raise ContractError(
                ErrorCode.UPSTREAM_TIMEOUT, "the language model timed out"
            ) from None
        except LLMProviderError:
            raise ContractError(
                ErrorCode.MODEL_PROVIDER_ERROR, "the language model provider failed"
            ) from None

    def _step(self, component: str, mark: float, **detail: str | int | bool) -> TraceStep:
        return TraceStep(
            component=component, elapsed_ms=(self._clock() - mark) * 1000, detail=detail
        )

    def _diagnostics(
        self,
        retrieval: RetrievalResult,
        context: ContextPack | None,
        prompt_sha: str | None,
        repairs: int,
        steps: list[TraceStep],
    ) -> AnswerDiagnostics:
        return AnswerDiagnostics(
            experiment=retrieval.diagnostics.experiment,
            retrieval_config_hash=retrieval.diagnostics.retrieval_config_hash,
            generation_config_hash=self._generation.config_hash,
            prompt_sha256=prompt_sha,
            dense_backend=retrieval.diagnostics.dense_backend,
            llm=self._llm.spec,
            hits=len(retrieval.hits),
            context_items=len(context.items) if context else 0,
            context_tokens=context.total_tokens if context else 0,
            repairs=repairs,
            steps=tuple(steps),
        )


def _validated(request: AskRequest | dict[str, Any]) -> AskRequest:
    if isinstance(request, AskRequest):
        return request
    try:
        return AskRequest.model_validate(request)
    except ValidationError as exc:
        raise ContractError(
            ErrorCode.INPUT_INVALID, "malformed AskRequest", {"errors": exc.error_count()}
        ) from None


def _inline(answer: str | None) -> list[str]:
    return prompts.INLINE_LABEL.findall(answer or "")
