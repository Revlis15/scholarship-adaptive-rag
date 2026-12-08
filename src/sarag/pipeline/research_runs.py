"""Local append-only experiment configuration and run receipts."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat

from sarag.contracts.ids import canonical_json, sha256_hex
from sarag.pipeline.config import PipelineConfig


class ResearchSpec(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    experiment_id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")
    parent_experiment_id: str | None
    hypothesis: str
    stage: str
    changed_component: str
    controlled_variables: list[str]
    snapshot_id: str
    snapshot_inventory_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    projection: str
    split: Literal["dev", "validation", "test"]
    metric_protocol: str
    pipeline: PipelineConfig
    expected_index_id: str


class MetricObservation(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    value: FiniteFloat | Literal["N/A", "NOT_RUN"]
    direction: Literal["higher", "lower"]
    numerator: FiniteFloat | None = None
    denominator: int | None = Field(default=None, ge=0)


class QueryObservation(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    qid: str
    groups: list[str] = Field(default_factory=list)
    metrics: dict[str, MetricObservation]
    details: dict[str, Any] = Field(default_factory=dict)


class ResearchOutcome(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    status: Literal["COMPLETED", "FAILED", "STOPPED"]
    metrics: dict[str, MetricObservation]
    per_query_results: list[QueryObservation]
    resource_usage: dict[str, Any]
    errors: list[str]
    limitations: list[str]
    decision: str
    next_experiment: str | None


def _write_new(path: Path, data: bytes) -> None:
    with path.open("xb") as handle:
        handle.write(data)


def begin_run(
    root: Path,
    spec: ResearchSpec,
    *,
    source_commit: str,
    index_identity: str,
    execution_environment: dict[str, Any],
    reproduction_command: list[str],
) -> Path:
    """Write pinned plans and a fresh run directory before any experiment starts."""
    configuration = canonical_json(spec.model_dump(mode="json"))
    config_digest = sha256_hex(configuration)
    plans = root / "configurations"
    plans.mkdir(parents=True, exist_ok=True)
    path = plans / f"{config_digest}.json"
    try:
        _write_new(path, configuration)
    except FileExistsError:
        if path.read_bytes() != configuration:
            raise ValueError("stored configuration failed digest verification") from None
    run = root / "runs" / str(uuid4())
    run.mkdir(parents=True)
    _write_new(
        run / "start.json",
        canonical_json(
            {
                "run_id": run.name,
                "status": "RUNNING",
                "started_at": datetime.now(UTC).isoformat(),
                "experiment_id": spec.experiment_id,
                "configuration_sha256": config_digest,
                "pipeline_config_hash": spec.pipeline.config_hash,
                "model_key": spec.pipeline.embedding.model_key,
                "source_commit": source_commit,
                "index_identity": index_identity,
                "environment": execution_environment,
                "reproduction_command": reproduction_command,
            }
        ),
    )
    return run


def finish_run(
    run: Path,
    outcome: ResearchOutcome,
    *,
    parent_run: Path | None = None,
    baseline_run: Path | None = None,
) -> None:
    """Publish a single terminal receipt without replacing earlier results."""
    start = json.loads((run / "start.json").read_bytes())
    if UUID(start["run_id"]) != UUID(run.name):
        raise ValueError("run directory does not match the start receipt")
    spec = _read_spec(run, start)
    comparisons: dict[str, dict[str, Any]] = {}
    for relation, reference in (("parent", parent_run), ("baseline", baseline_run)):
        if reference is None:
            comparisons[relation] = {"status": "NOT_RUN"}
            continue
        prior_start = json.loads((reference / "start.json").read_bytes())
        prior_spec = _read_spec(reference, prior_start)
        if relation == "parent" and prior_spec.experiment_id != spec.parent_experiment_id:
            raise ValueError("selected parent run does not match the specification")
        prior = ResearchOutcome.model_validate(
            {
                k: v
                for k, v in json.loads((reference / "outcome.json").read_bytes()).items()
                if k in ResearchOutcome.model_fields
            }
        )
        comparisons[relation] = {
            "run_id": prior_start["run_id"],
            "configuration_sha256": prior_start["configuration_sha256"],
            "metrics": metric_deltas(spec, prior_spec, outcome.metrics, prior.metrics),
            "queries": _query_deltas(
                spec, prior_spec, outcome.per_query_results, prior.per_query_results
            ),
        }
    _write_new(
        run / "outcome.json",
        canonical_json(
            outcome.model_dump(mode="json")
            | {"finished_at": datetime.now(UTC).isoformat(), "comparisons": comparisons}
        ),
    )


def _read_spec(run: Path, start: dict[str, Any]) -> ResearchSpec:
    digest = start["configuration_sha256"]
    if (
        not isinstance(digest, str)
        or len(digest) != 64
        or any(c not in "0123456789abcdef" for c in digest)
    ):
        raise ValueError("invalid stored configuration digest")
    spec = (run.parent.parent / "configurations" / f"{digest}.json").read_bytes()
    if sha256_hex(spec) != digest:
        raise ValueError("stored configuration failed digest verification")
    return ResearchSpec.model_validate_json(spec)


def _query_deltas(
    spec: ResearchSpec,
    prior_spec: ResearchSpec,
    current: list[QueryObservation],
    prior: list[QueryObservation],
) -> dict[str, Any]:
    old = {q.qid: q for q in prior}
    new = {q.qid: q for q in current}
    if len(old) != len(prior) or len(new) != len(current):
        raise ValueError("duplicate query ID in a run")
    matched = {}
    groups: dict[str, dict[str, dict[str, int]]] = {}
    for qid in sorted(new.keys() & old.keys()):
        q, p = new[qid], old[qid]
        if set(q.groups) != set(p.groups):
            raise ValueError("query groups differ between runs")
        matched[qid] = metric_deltas(spec, prior_spec, q.metrics, p.metrics)
        for metric, delta in matched[qid].items():
            change = delta["improvement"]
            if not isinstance(change, float):
                continue
            label = "improved" if change > 0 else "declined" if change < 0 else "unchanged"
            for group in set(q.groups):
                bucket = groups.setdefault(group, {}).setdefault(metric, {})
                bucket[label] = bucket.get(label, 0) + 1
    return {
        "matched": matched,
        "groups": groups,
        "only_current": sorted(new.keys() - old.keys()),
        "only_reference": sorted(old.keys() - new.keys()),
    }


def metric_deltas(
    current: ResearchSpec,
    reference: ResearchSpec,
    actual: dict[str, MetricObservation],
    prior: dict[str, MetricObservation],
) -> dict[str, dict[str, Any]]:
    """Compare either parent or root baseline on the same metric, scope and split."""
    keys = ("snapshot_id", "snapshot_inventory_sha256", "projection", "split", "metric_protocol")
    if any(getattr(current, key) != getattr(reference, key) for key in keys):
        raise ValueError("incompatible metric cohorts or protocol")
    result = {}
    for metric, now in actual.items():
        old = prior.get(metric)
        if old is not None and old.direction != now.direction:
            raise ValueError(f"metric direction differs for {metric}")
        record: dict[str, Any] = {
            "value": now.value,
            "reference": old.value if old else "NOT_RUN",
            "absolute": "N/A",
            "relative": "N/A",
            "improvement": "N/A",
        }
        if old is not None and isinstance(now.value, float) and isinstance(old.value, float):
            change = now.value - old.value
            record.update(
                absolute=change,
                relative=change / abs(old.value) if old.value else "N/A",
                improvement=change if now.direction == "higher" else -change,
            )
        result[metric] = record
    return result
