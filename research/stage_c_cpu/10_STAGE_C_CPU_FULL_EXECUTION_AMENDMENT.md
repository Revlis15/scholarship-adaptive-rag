# SL26-RP1-STAGE-C-EXEC-AMENDMENT-V3-CPU-FULL

Frozen before Dev generation, 2026-12-21. Retain 00–07, V2 through V2.2 and the JUDGE_CAL erratum. Pilot table §1 mislabels C and D. The signed-off model pins, CPU configs and fetched manifests control. Revision applies to tokenizer too.

|Arm|Checkpoint|Revision|Pilot evidence on vLLM CPU 0.34.0|
|---|---|---|---|
|G010A|Qwen3-4B|1cfa9a7208912126459214e8b04321603b3df60c|BF16 UnquantizedLinearMethod|
|G010B baseline|Qwen3-8B|b968826d9c46dd6066d109eabc6255188de91218|BF16 UnquantizedLinearMethod|
|G010C|Qwen3-8B-FP8|220b46e3b2180893580a4454f21f22d3ebb187d3|FP8 e4m3 block 128x128 weight-only W8A16 CPUFp8BlockScaledMMKernel|
|G010D|Qwen3-14B-FP8|9a283b4a5efbc09ce247e0ae5b02b744739e525a|same FP8 weight-only W8A16|
|G010E exploratory|gpt-oss-20b|6cee5e81ee83917806bbde320786a8fb61efebee|MXFP4 packed experts W4A16 CPUExpertsMxfp4, BF16 attention|

Pilot BF16 activations and effective KV cache throughout. BF16 linear path A/B, emulated quantized C/D/E per probe and source. Internal arithmetic and accumulation UNVERIFIED. Recheck probes per run. No GPU equivalence, L4 kernel inference or W8A8 claim. E failed original EQ-5 and repeated 8/9. No additional diagnostic given independent staging, reference and shutdown cost uncertainty under $0.10.

Which fixed generator best grounds answers under P00/C00 on this CPU? A–D alone eligible after complete evaluation. Compare A−B and D−C within family/recipe as size-associated contrasts with distinct training checkpoints. C−B is a matched nominal size comparison of published checkpoints including quantization recipe and runtime effects. D−B mixes size and format. E−B descriptive only, also changes architecture, training, template and reasoning allowance. No causal isolation. No selection now.

Use only Dev 73 in frozen order plus separate first ten repeats, excluded from scoring. Keep grounded-v2, greedy seed 20261209, top_p 1, temperature 0, 8192 context, Qwen thinking off 512, Harmony low 2048. Preserve raw including malformed, length stops and absent final. No quality retries. J000 INVALID including missing final gets GAS zero, no judge. Keep 07 GAS and components, 06 agreement and bias, V2.1 calibration. Mean over 73. Use stagec_gas.paired aligned per question 10000 seed 1103 95% percentile intervals, report dropped pairs and all declared contrasts, no simultaneous coverage claim. Technical missing stays missing, suppress final selection for incomplete primary data.

Sequential A through E. One fresh process retry per interrupted arm for infrastructure loss only, each transient transfer up to three attempts. Restore verified records only, quarantine invalid bytes, stop on config drift, conflicting duplicates, model failure, permission denial or deadline. No pilot repeats. $5.50 incremental all-in and $9.29 cumulative compute including prior estimated $1.159. Count disk, operations, cache and cleanup. Independent GCE termination with auto-delete, earlier guest cutoff. Recheck elapsed spend at every boundary and before retry. Defer E if reserve insufficient. No judge calls.
