"""Export aggregate-only rows for the existing Vietnamese-locale workbook."""

import csv
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parent


def number(value, digits=6):
    return "N/A" if value is None else f"{value:.{digits}f}".replace(".", ",")


def excel_row(row):
    delta_ms = json.loads(row["latency_delta_e000"]).get("mean", {}).get("absolute_ms")
    series = {"A": "A · Top-10 chunks", "B": "B · Top-50 candidates"}[row["series"]]
    treatment = {
        "E001": "Structural Gold + section-aware 1200/0, E5 dense",
        "E004Q": "Qwen3 bfloat16 fixed 1200/0, dense",
    }[row["experiment"]]
    return [
        row["experiment"], row["parent"], series, treatment,
        number(row["recall"]), number(row["delta_recall"]),
        number(row["mrr"]), number(row["delta_mrr"]),
        number(row["ndcg"]), number(row["delta_ndcg"]),
        number(row["mean_ms"], 2), number(row["p95_ms"], 2), number(delta_ms, 2),
        row["decision"], row["run_id"],
    ]


def main():
    rows = json.loads((ROOT / "workbook_rows.json").read_bytes())
    new_rows = sorted(
        (row for row in rows if row["experiment"] in {"E004Q", "E001"}),
        key=lambda row: (row["experiment"] != "E004Q", row["series"]),
    )
    with (ROOT / "workbook_metrics_append.tsv").open("x", newline="", encoding="utf-8") as out:
        csv.writer(out, delimiter="\t", lineterminator="\n").writerows(map(excel_row, new_rows))


if __name__ == "__main__":
    main()
