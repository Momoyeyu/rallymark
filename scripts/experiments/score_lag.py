"""Post-hoc lag diagnostic. Fit on early score identities and evaluate later games."""

import argparse
import csv
from itertools import pairwise
from pathlib import Path
from statistics import median

from evaluate_score_paths import (
    CATALOG,
    MATCHES,
    ROOT,
    digest,
    metrics,
    read_csv,
    read_json,
    reference_rows,
)


def identity(event):
    return (event["game"], *event["post"])


def align(reference, predictions):
    observed = {}
    for row in predictions:
        observed.setdefault(identity(row), []).append(row)
    truth = {identity(row): row for row in reference}
    assert len(truth) == len(reference)
    return [
        {
            "game": key[0],
            "point": sum(key[1:]),
            "predicted_end_s": values[0]["end_s"],
            "residual_s": round(values[0]["end_s"] - truth[key]["end_s"], 4),
        }
        for key, values in observed.items()
        if len(values) == 1 and key in truth
    ]


def translate(rows, cuts, duration, lag):
    result = []
    for row in rows:
        start = cuts[row["game"] - 2]
        stop = cuts[row["game"] - 1] if row["game"] <= len(cuts) else duration
        left = max(start, row["start_s"] - lag)
        right = min(stop, row["end_s"] - lag)
        if left < right:
            result.append(row | {"start_s": left, "end_s": right})
    return result


def save(path, rows):
    with path.open("w", newline="") as out:
        writer = csv.DictWriter(out, list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path)
    parser.add_argument("--inputs", type=Path, default=ROOT / "docs/data/score-paths")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    catalog = {r["id"]: r for r in read_csv(CATALOG)}
    source = read_json(args.dataset / "annotated/manifest.json")
    all_cases = {}
    residuals = []
    for match_id in MATCHES:
        clip = match_id.split("-")[0]
        case = read_json(args.inputs / clip / "clean.json")
        entry = catalog[match_id]
        label_file = args.dataset / entry["annotation_path"]
        assert digest(label_file) == case["label_sha256"]
        meta = next(item for item in source["items"] if item["id"] == match_id)
        ref = reference_rows(
            label_file, float(entry["fps"]), meta["players_AB"], clip == "macao"
        )
        predicted = case["outputs"]["greedy"]
        rows = align(ref, predicted)
        residuals.extend({"clip": clip, **row} for row in rows)
        early = [
            row["residual_s"] for row in rows if row["game"] == 1 and row["point"] <= 5
        ]
        assert len(early) == 5
        all_cases[clip] = {
            "cuts": case["cuts_s"],
            "early": median(early),
            "duration": float(entry["duration_s"]),
            "reference": [r for r in ref if r["game"] > 1],
            "prediction": [r for r in predicted if r["game"] > 1],
        }
    results = []
    for clip, case in all_cases.items():
        (other,) = [v for k, v in all_cases.items() if k != clip]
        lags = {
            "original": 0.0,
            "constant_1s": 1.0,
            "other_match_first_five": other["early"],
            "own_first_five": case["early"],
        }
        for condition, lag in lags.items():
            shifted = translate(case["prediction"], case["cuts"], case["duration"], lag)
            assert len(shifted) == len(case["prediction"])
            assert all(
                left["end_s"] <= right["start_s"] for left, right in pairwise(shifted)
            )
            values = metrics(case["reference"], shifted, case["cuts"][1:])
            results.append(
                dict(clip=clip, condition=condition, shift_earlier_s=lag, **values)
            )
    args.output.mkdir(exist_ok=True, parents=True)
    save(args.output / "score-aligned-residuals.csv", residuals)
    save(args.output / "early-calibration.csv", results)


if __name__ == "__main__":
    main()
