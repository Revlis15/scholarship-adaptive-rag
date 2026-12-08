from __future__ import annotations

import json
from pathlib import Path

import pytest

from sarag.pipeline.config import PipelineConfig
from sarag.pipeline.research_runs import (
    MetricObservation,
    QueryObservation,
    ResearchOutcome,
    ResearchSpec,
    begin_run,
    finish_run,
)


def test_run_ledger_preserves_parent_deltas_and_repeated_runs(tmp_path: Path) -> None:
    base = ResearchSpec(
        experiment_id="E000",
        parent_experiment_id=None,
        hypothesis="Fixture",
        stage="dev",
        changed_component="none",
        controlled_variables=["cohort"],
        snapshot_id="test",
        snapshot_inventory_sha256="0" * 64,
        projection="extended",
        split="dev",
        metric_protocol="test",
        pipeline=PipelineConfig(pipeline_id="test"),
        expected_index_id="test",
    )

    def start(spec: ResearchSpec) -> Path:
        return begin_run(
            tmp_path,
            spec,
            source_commit="fixture",
            index_identity="fixture",
            execution_environment={"local": True},
            reproduction_command=["fixture"],
        )

    def outcome(latency: float) -> ResearchOutcome:
        metrics = {
            "latency": MetricObservation(value=latency, direction="lower"),
            "generation": MetricObservation(value="NOT_RUN", direction="higher"),
        }
        return ResearchOutcome(
            status="COMPLETED",
            metrics=metrics,
            per_query_results=[
                QueryObservation(qid="fixture-1", groups=["direct"], metrics=metrics)
            ],
            resource_usage={},
            errors=[],
            limitations=[],
            decision="review",
            next_experiment=None,
        )

    parent = start(base)
    finish_run(parent, outcome(10.0))
    child = base.model_copy(update={"experiment_id": "E001", "parent_experiment_id": "E000"})
    run = start(child)
    finish_run(run, outcome(8.0), parent_run=parent, baseline_run=parent)
    assert start(child) != run
    comparisons = json.loads((run / "outcome.json").read_bytes())["comparisons"]
    latency = comparisons["parent"]["metrics"]["latency"]
    assert latency["absolute"] == -2 and latency["relative"] == -0.2 and latency["improvement"] == 2
    assert comparisons["baseline"]["metrics"]["generation"]["absolute"] == "N/A"
    assert comparisons["parent"]["queries"]["groups"] == {"direct": {"latency": {"improved": 1}}}
    with pytest.raises(FileExistsError):
        finish_run(run, outcome(9.0))
    foreign = start(child.model_copy(update={"split": "validation"}))
    with pytest.raises(ValueError, match="incompatible metric cohorts"):
        finish_run(foreign, outcome(8.0), parent_run=parent)
