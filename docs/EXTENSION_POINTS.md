# Research extension points after the M3 baseline (not implemented)

The baseline (`BASELINE_HYBRID_RRF` retrieval + `BaselineAnswerService`) stays fixed so every
improvement can be measured as an ablation against it. Each improvement below is a new,
versioned component or profile; none changes the baseline's code path or configuration hash.

| Improvement | Where it attaches | Contract | Baseline today |
|---|---|---|---|
| Adaptive retrieval (query-type budgets, pass-2 rescue) | new `RetrievalConfig` profile + a controller around `BaselineHybridRetriever.search`; QueryFrame from PC10 | PC10, PC11 (`pass_no` 2, same build, clamped scope), T30 | one pass, fixed k, no query framing |
| Evidence trust and confidence control | between `context.assemble` and generation: an evidence assessor filling `EvidenceAtom.polarity` / `support_status`, plus a post-generation claim verifier | PC17, PC19, SC17, SC21, SC22, T17, T34 | `polarity = UNASSESSED`; citations only checked to resolve |
| Conflict detection | over `ScopedClaim`s extracted from the context items | PC16, SC19, SC20, T16, T35 | none |
| Knowledge-gap detection and triage | consumer of healthy-retrieval ABSTAIN outcomes (never system failures) | PC20, SC23, ST04, T20, T28 | ABSTAIN reasons recorded, no gap signal |
| Answer / clarify / abstain policy | replaces the fixed rule in `BaselineAnswerService.ask` with a versioned `AnswerPolicy` | PC17, SC21 (CLARIFY), T01, T29 | ANSWER or ABSTAIN only |

Rules for every extension: keep retrieval scope/membership/freshness gates and citation
minting from context; keep system failures (typed errors) separate from evidence outcomes;
report only E00 NON_BENCHMARK until owner-approved Gold, qrels and source admission exist.
