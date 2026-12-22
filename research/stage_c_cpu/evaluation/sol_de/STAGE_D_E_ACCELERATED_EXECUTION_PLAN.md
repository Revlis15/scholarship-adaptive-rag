# Stage D/E accelerated execution plan

**Applicability:** confirmed against `research_profile_20261215/00_ROADMAP_A-G.md`, `02_STAGE_B_SYNTHESIS.md`, `preprocessing/PREPROCESSING_EXPERIMENT_PLAN.md`, Stage C amendment `07_STAGE_C_EXECUTION_AMENDMENT_AND_FREEZE.md`, and `claude_gcp_standardization_20261209/12_EXPERIMENT_MATRIX_V2.csv`. This is a preparation artifact only. No real Stage D/E run, held-out inspection, judge call, or new cloud resource was performed.

## Scope

The roadmap assigns G000–G007 and G020–G028 to Stage D. Stage E is the selection of the Best Fixed RAG after the Stage D Dev analysis. Adaptive RAG A001–A005 is Stage F and is out of scope. AB01, V001 and T900 are Stage G and are out of scope. Wave 3 E021H/E021O/E021T is not part of this accelerated plan. Confirm available rankings for the proposed matrix before assigning any new retrieval work.

The 73-question Dev split remains the only allowed selection split. Validation and Test remain closed. P00/C00, corpus, QREL, Ground Truth, C00 context bundle, frozen prompts and existing Stage C outputs remain immutable.

## Candidate contexts and outstanding freeze

Stage B closed with the following candidates and no Best Fixed selection: C00 is E004M dense with k in {5, 8, 10}; C01 is R30 with k in {3, 5, 8}; C11 is TOK512+R30. C11 is compared by equal context-token budget because its mean chunk is about 431 tokens versus about 262 for C00/C01. E021O is a historical reference only and is not executed here. The generator, prompt, decoding, output cap, context bytes and model revision must be frozen before each arm. Stage C G010 is already complete and supplies the eligible generator configurations. No G010 rerun is authorized.

## Proposed V2 matrix and workload scenarios

Each single condition has 73 Dev questions. The formulas below count raw generation records before any explicitly declared generation-repeat or judge-repeat records.

| Group | Conditions | Workload formula | Records | Dependency / decision |
|---|---:|---:|---:|---|
| G000 | 1 | 1 × 73 | 73 | Closed-book reference |
| G001–G004 | 4 | 4 × 73 | 292 | E000, E001L, E002R / E021H hybrid and E004M respectively |
| G005 | 1 | 1 × 73 | 73 | Best Wave 3 / E004Q. E004Q is OFFICIAL_COMPLETE. Confirm the intended ranking and its compatibility before reuse |
| G006 | 1 | 1 × 73 | 73 | Fixed B4/B5 retrieval candidate compared against G000–G005, prerequisite to G027/028 |
| G007 | 1 | 1 × 73 | 73 | Adaptive comparison is a later roadmap item and remains deferred while F is out of scope |
| **G000–G007** | **8** | **8 × 73** | **584** | **No real execution until dependencies and owner gates are closed** |
| G020 | 3 temperatures | 3 × 73 | 219 | temperature {0, 0.3, 0.7} |
| G021 | 3 budgets | 3 × 73 | 219 | context budget {1500, 3000, 6000} |
| G022 | 3 orderings | 3 × 73 | 219 | rank, reversed, document-grouped |
| G023 | 2 citation policies | 2 × 73 | 146 | inline required, optional |
| G024 | 2 abstention policies | 2 × 73 | 146 | declared policies, all lost answers reported |
| G025 | 2 thinking modes | 2 × 73 | 146 | on/off |
| G026 | 2 quantizations | 2 × 73 | 146 | Q4_K_M and Q8_0 |
| G027 | 3 prompt strategies | 3 × 73 | 219 | grounded-v2, extract-then-answer, checklist-eligibility |
| G028 | 3 output caps | 3 × 73 | 219 | max output {256, 400, 800} |
| **G020–G028** | **23 conditions** | **23 × 73** | **1,679** | **Each arm changes one declared variable only** |

The nominal Stage D matrix total is 2,263 raw records (584 + 1,679). All these rows are PROPOSED. G020 also asks for variance over three seeds despite a 3x multiplier. A full 3×3 design adds 438 records (2,701 nominal). Resolve seeds and reuse before freezing. G007 conflicts with the Stage F dependency, so keep it on the register pending resolution. The executable workload must report deferred arms separately and must never replace them with synthetic data.

## Stage E Best Fixed decision

Stage E starts only after eligible Stage D Dev arms have complete deterministic J000 and the approved independent judge outputs. Compare eligible fixed configurations including the RP1 candidates. G000 is a reference. Freeze eligibility and selection rules before observing D results. Selection uses the frozen GAS/J000 protocol, paired question alignment and the declared uncertainty procedure. It is a Dev-only selection. This plan does not select a winner and does not open Validation or Test.

## Measurements and budget evidence

The completed Stage C CPU report measured total elapsed execution at 8,466.868 seconds. Per-arm main generation was A 458.96 s, B 799.92 s, C 1,270.74 s, D 2,635.09 s and exploratory E 671.97 s. These are batch timings including checkpoint writes, not per-request latency. Measured host RAM peaks were 21.28, 30.41, 23.59, 30.83 and 27.79 GiB respectively. They are reference measurements for sizing only.

The Stage C cost ledger reports a list-price incremental estimate of $1.619419, cumulative estimate $2.778419, compute cap $9.29 and remaining cumulative estimate $6.511581. It is not an invoice. Stage D/E has no approved budget in this preparation artifact. The matrix identifies GCP-GPU-V1 as official, while local execution is development/synthetic only. Any real GCP run needs separate owner budget, model pins, approved runtime configuration, private storage/IAM and shutdown controls. No paid API or new GCP spend is authorized by this plan.

## Critical path and controls

1. Freeze the Stage D context matrix and generator configuration from existing Stage B/C artifacts. Verify every input and configuration hash.
2. Resolve G005 ranking and G007 dependency before launch. Do not run Wave 3 or Adaptive RAG under this plan.
3. Execute eligible G000–G006 and G020–G028 in dependency order only after owner runtime approval. For each condition, preserve 73 raw outputs, input/output hashes, finish reasons, runtime metrics, checkpoint receipts and a cost entry.
4. Run deterministic QA and the frozen J000/judge workflow. A technical failure is recorded and retried only under the frozen technical policy. A poor answer never triggers a generation retry.
5. Run Stage E selection on Dev only. Freeze one Best Fixed configuration before any downstream stage.

Every run must stop on a missing model pin, prompt hash, context hash, split identity, budget reservation, IAM gate, or checksum. No arm may read Validation/Test, treatment mapping or judge answer keys. Raw restricted evidence stays outside Git.

## Current applicability decision

The current roadmap is applicable. Stage B is closed exploratory Dev and explicitly says not to choose Best Fixed yet. Stage C generation is complete but evaluation is still pending. Thus this artifact is an execution preparation plan, not authorization to start Stage D/E. The next executable step is to complete the Sol judge migration/calibration gates, then obtain separate Stage D runtime authorization.

## Scheduling constraints

Use preprocessing/PREPROCESSING_PHASE1_RESULTS.md. P02 remains a candidate. Benefits concentrate in one document, so compare document diversity and reserve validation for G. P00 is the baseline. Defer hierarchical/parent-child decisions to the D freeze. Reuse only verified byte-identical split, preprocessing, ranking, tokenizer, packing and generation fingerprints. C00/C01 supply 6 k settings × 73 = 438 potential contexts. Add 73 per C11 budget, with k still open. Map overlap to G004/G006 before counting. G025 requires hybrid support and G026 requires separately pinned GGUF weights. No CPU equivalence follows from Stage C.

If Stage B rankings cover every needed depth, re-slicing needs zero new retrieval or rerank calls. Otherwise budget 73 searches per missing index and up to 2,190 query-document pairs per missing R30 run. New representations require separate indexing. Verify actual cache hashes before claiming savings. Local hardware throughput for these arms is unverified. The Stage C 8-vCPU high-memory VM offers a sizing reference only. Reconfirm memory for 6000-token contexts and thinking mode.

At Stage C A–D speeds, 31 main batches alone project to 3.95–22.69 h (USD 2.58–14.82 VM only at the historical USD 0.65291352/h). Add staging, load, disk, synchronization, generation repeats and cleanup. This extrapolation assumes unchanged lengths and throughput. Each independent judge would face 2,263 main judgments plus protocol repeats under that scenario. At the measured synthetic 15.248 s/item Sol would take approximately 9.59 h before quota waits. Claude throughput and limits remain unknown. Actual Sol reference in ../sol/CODEX_SOL_USAGE_SUMMARY.json. The 48 h sequence is calibration in parallel, Claude seal, Sol Dev, paired analysis, D freeze/authorization, generation, QA, independent judgments, then E. Quota resets and unresolved matrix choices prevent a firm deadline.
