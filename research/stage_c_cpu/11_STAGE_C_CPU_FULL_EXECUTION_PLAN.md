# V3 execution gate, 2026-12-21

Pre-generation amendment SHA256 43bfe90b688c5ac3a6c593bd1594a85819d4c4b7af0ac7b7ce3442c48f3a350e. Removed a stray command suffix before this freeze. Run full/build.py from execution_cpu. Keep scripts and config checksums. Use only main and warm repeat. One offline batch per pass, engine scheduling automatic, no additional warmup. Per-request engine metrics where available, batch wall includes checkpoint writes. Record host RAM, process RSS samples, startup, model load and teardown separately.

Cloud Billing Catalog Singapore on-demand 2026-12-21 USD/h 8×0.042747710 + 64×0.004858310 plus 150×0.11/730 for balanced disk. Reserve $0.30 for operations, storage, transfer, provisioning variance and cleanup. 27000s GCE DELETE, 26400s guest timeout, no external IP. Earlier stop overrides estimate. Check VM identity and delete stopped VM and auto-delete disk, verify absence, remove only temporary repo reader. No automatic retry.

Pinned tokenizer main+repeat counts 137608+18033 Qwen, 136548+17883 Harmony. Max pilot load + tokens / main prefill + 83×(250 or 700) / aggregate decode gives A–E 2001,3199,2757,4466,4629 seconds. 1.5× total plus 1200s shared boot, staging, sync and cleanup allowance gives $5.33 including reserve. Cold Dev speed uncertain. E needs >7300 guest seconds left. Stops checked by timeout and GCE independently.

Restore by mirroring immutable arm/pass/items from GCS under full/restore, validating object copies against receipt where available, bundling by generation under private inputs, importing via v3.restore and resuming only missing work. Keep conflicts separate, never overwrite old objects. Recompute remaining deadline before retry. No new grant for result reads. Local fresh directory fixture only.

GCP account checked against active owner context, project number 799956999127, zone asia-southeast1-b, c3-highmem-8 8/65536 MiB, C3 available 8, PGA research subnet, PAP enforced and uniform bucket access. Compute, actAs and AR policy permissions checked. Verify all staged bytes again inside VM.
