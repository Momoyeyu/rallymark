# /// script
# requires-python = ">=3.10,<3.13"
# dependencies = ["numpy==1.26.4"]
# ///
"""Leave one complete clip out when learning which proposed deletions risk a missed rally."""

import argparse
import csv
import json
from bisect import bisect_right
from collections import Counter
from dataclasses import dataclass
from itertools import combinations
from math import log1p
from pathlib import Path

import numpy as np
from evaluate_grid import ROOT, sha256, write_json
from score_ablation import ARCHIVE, DATA, DATASET, conditions, load, load_index, replay
from selection_risk import metrics, perturbations, retention_sets, summarize

TRAIN = ("clean", "missing_1", "stale_1")
DEPTHS = (0, 4)
PENALTY = 0.05
VISUAL = ("tad", "support", "duration")
TIMING = ("left_gap", "right_gap", "left_present", "right_present")
SCORES = ("closed", "previous_connected", "next_connected")
MODELS = {
    "motion": VISUAL,
    "no_scores": VISUAL + TIMING,
    "no_motion": TIMING + SCORES,
    "full": VISUAL + TIMING + SCORES,
}


def features(pool):
    anchors = [i for i, r in enumerate(pool) if "score_evidence" in r]

    def connected(k):
        if not 0 < k < len(anchors):
            return 0
        left = pool[anchors[k - 1]]["score_evidence"]
        right = pool[anchors[k]]["score_evidence"]
        return int(left["post"] == right["pre"])

    result = {}
    for i, r in enumerate(pool):
        if "score_evidence" in r:
            continue
        j = bisect_right(anchors, i)
        left = pool[anchors[j - 1]] if j else None
        right = pool[anchors[j]] if j < len(anchors) else None
        result[i] = {
            "tad": r["tad_score"] or 0,
            "support": log1p(len(r["tad_indices"])),
            "duration": log1p(r["end_s"] - r["start_s"]),
            "left_gap": log1p(r["start_s"] - left["end_s"]) if left else 0,
            "right_gap": log1p(right["start_s"] - r["end_s"]) if right else 0,
            "left_present": int(left is not None),
            "right_present": int(right is not None),
            "closed": connected(j),
            "previous_connected": connected(j - 1),
            "next_connected": connected(j + 1),
        }
    return result


@dataclass
class Case:
    scenario: str
    position: int
    pool: list
    candidates: dict
    controls: dict


def simulations(index, video, config):
    folder = f"{ARCHIVE}/raw/{video['id']}"
    tad = load(index, f"{folder}/tad/predictions.json")["rallies"]
    ocr = load(index, f"{folder}/ocr/predictions.json")["rallies"]
    readings = load(index, f"{folder}/ocr/observations.json")
    for scenario, position, events, samples in perturbations(
        ocr, readings, config["score_confidence"]
    ):
        output = replay(tad, events, samples, video["duration_s"], config)
        sets = retention_sets(output)
        _, _, pool = next(sets)
        controls = {
            (m, d): rows
            for m, d, rows in sets
            if d in DEPTHS and m in ("context", "tad")
        }
        yield Case(scenario, position, pool, features(pool), controls)


def training_rows(cases, gt):
    """Assign equal mass to each clip, then condition, injection and candidate."""
    selected = [c for c in cases if c.scenario in TRAIN and c.candidates]
    count = Counter(c.scenario for c in selected)
    assert set(count) == set(TRAIN)
    for c in selected:
        full = metrics(gt, c.pool)["matches"]
        weight = 1 / (len(TRAIN) * count[c.scenario] * len(c.candidates))
        for i, x in c.candidates.items():
            loss = full - metrics(gt, c.pool[:i] + c.pool[i + 1 :])["matches"]
            assert loss in (0, 1)
            yield x, loss, weight


def fit(examples, names):
    x = np.array([[row[k] for k in names] for row, _, _ in examples], dtype=float)
    y = np.array([v for _, v, _ in examples])
    w = np.array([mass for _, _, mass in examples])
    w /= w.sum()
    mean = w @ x
    scale = np.sqrt(w @ ((x - mean) ** 2))
    scale[scale < 1e-10] = 1
    x = np.column_stack((np.ones(len(y)), (x - mean) / scale))
    penalty = np.diag([0.0] + [PENALTY] * len(names))
    beta = np.zeros(x.shape[1])
    for _ in range(50):
        p = 1 / (1 + np.exp(-(x @ beta)))
        gradient = x.T @ (w * (p - y)) + penalty @ beta
        if np.max(np.abs(gradient)) < 1e-10:
            break
        hessian = x.T @ ((w * p * (1 - p))[:, None] * x) + penalty
        beta -= np.linalg.solve(hessian, gradient)
    else:
        raise ValueError("Logistic regression did not converge")
    return {
        "mean": mean.round(10).tolist(),
        "scale": scale.round(10).tolist(),
        "beta": beta.round(10).tolist(),
    }


def predict(candidates, models):
    """The selector receives features and fitted parameters only."""
    scores = {i: {"tad": x["tad"]} for i, x in candidates.items()}
    for name, model in models.items():
        for i, row in candidates.items():
            x = np.array([row[k] for k in MODELS[name]])
            z = (x - model["mean"]) / model["scale"]
            scores[i][name] = round(float(model["beta"][0] + z @ model["beta"][1:]), 9)
    return scores


def without(pool, drop):
    return [r for i, r in enumerate(pool) if i not in drop]


def calibrate(examples, validation):
    """For each ranker, stop before the first tied score group that costs any match."""
    limits = {"tad": None, "motion": None, "full": None}
    audit = []
    for key, (cases, gt) in validation.items():
        train = [k for k in examples if k != key]
        assert len(train) == 4 and key not in train
        samples = [s for k in train for s in examples[k]]
        models = {k: fit(samples, MODELS[k]) for k in ("motion", "full")}
        first_unsafe = {name: None for name in limits}
        for case in cases:
            if case.scenario not in TRAIN:
                continue
            scores = predict(case.candidates, models)
            base = metrics(gt, case.pool)["matches"]
            for name, limit in first_unsafe.items():
                values = sorted({x[name] for x in scores.values()})
                for t in values:
                    if limit is not None and t >= limit:
                        break
                    drop = {i for i, x in scores.items() if x[name] <= t}
                    if metrics(gt, without(case.pool, drop))["matches"] < base:
                        first_unsafe[name] = t
                        break
        for name, t in first_unsafe.items():
            if t is not None and (limits[name] is None or t < limits[name]):
                limits[name] = t
        audit.append({"validation": key, "train": train, "first_unsafe": first_unsafe})
    return limits, audit


def policies(case, scores, limits):
    for depth in DEPTHS:
        controls = {k: case.controls[k, depth] for k in ("context", "tad")}
        budget = len(case.pool) - len(controls["context"])
        for name in MODELS:
            order = sorted(scores, key=lambda i: scores[i][name])
            controls[name] = without(case.pool, set(order[:budget]))
        for name, rows in controls.items():
            assert len(rows) == len(case.pool) - budget
            yield name, depth, rows
    yield "keep_all", -1, case.pool
    for name, t in {"tad_fixed": 0.10, "full_fixed": 0.0, **limits}.items():
        key = name.removesuffix("_fixed")
        drop = {i for i, x in scores.items() if t is None or x[key] < t}
        yield name, -1, without(case.pool, drop)
        if name == "full":
            ranked = sorted(scores, key=lambda i: scores[i]["tad"])
            yield "tad_matched", -1, without(case.pool, set(ranked[: len(drop)]))


def evaluate_case(video, case, scores, limits, gt, audit):
    before = metrics(gt, case.pool)
    anchors = [r for i, r in enumerate(case.pool) if i not in scores]
    anchor_matches = metrics(gt, anchors)["matches"]
    checked = set()
    for name, depth, rows in policies(case, scores, limits):
        budget = len(case.pool) - len(rows)
        # Any maximum matching of the anchors can be extended by augmenting paths.
        maximum_kept = min(before["matches"], anchor_matches + len(scores) - budget)
        if audit and budget not in checked:
            best = max(
                metrics(gt, without(case.pool, drop))["matches"]
                for drop in combinations(scores, budget)
            )
            if best != maximum_kept:
                raise ValueError("Budget bound disagrees with exhaustive search")
            checked.add(budget)
        after = metrics(gt, rows)
        assert after["matches"] <= maximum_kept
        yield {
            "video": video,
            "scenario": case.scenario,
            "ocr_index": case.position,
            "strategy": name,
            "depth": depth,
            "gt": len(gt),
            "pool": len(case.pool),
            "base_matches": before["matches"],
            "base_fp03": before["unmatched03"],
            "removed": budget,
            "oracle_min_loss": before["matches"] - maximum_kept,
            "lost_matches": before["matches"] - after["matches"],
            "lost_covered": before["covered"] - after["covered"],
            "lost_gt_s": round(before["gt_s"] - after["gt_s"], 6),
            "fp03_reduction": before["unmatched03"] - after["unmatched03"],
        }


def run(output, audit):
    index = load_index()
    config = conditions(index)["original_on"]
    frozen = json.loads((DATA / "selection-risk/protocol.json").read_text())
    assert frozen["settings"] == config
    for path, digest in frozen["sha256"].items():
        if sha256(ROOT / path) != digest:
            raise ValueError(f"Changed simulation input: {path}")
    videos = load(index, f"{DATASET}/dataset.json")["videos"]
    hashes = {v["id"]: v["sha256"] for v in videos}
    assert len(set(hashes.values())) == len(videos) == 6
    cases = {v["id"]: list(simulations(index, v, config)) for v in videos}
    output.mkdir(parents=True, exist_ok=True)
    folds, predictions, trials = [], [], []
    for held_out, test_cases in cases.items():
        train = [k for k in cases if k != held_out]
        assert len(train) == 5 and hashes[held_out] not in {hashes[k] for k in train}
        by_clip = {}
        validation = {}
        for key in train:
            labels = load(index, f"{DATASET}/gt/{key}.json")["rallies"]
            samples = list(training_rows(cases[key], labels))
            assert abs(sum(w for _, _, w in samples) - 1) < 1e-9
            by_clip[key] = samples
            validation[key] = cases[key], labels
        limits, inner = calibrate(by_clip, validation)
        examples = [s for values in by_clip.values() for s in values]
        models = {k: fit(examples, names) for k, names in MODELS.items()}
        folds.append(
            {
                "held_out": held_out,
                "train": train,
                "examples": len(examples),
                "critical": sum(y for _, y, _ in examples),
                "models": models,
                "cutoffs": limits,
                "inner": inner,
            }
        )
        ranks = [predict(case.candidates, models) for case in test_cases]
        held_out_labels = load(index, f"{DATASET}/gt/{held_out}.json")["rallies"]
        for case, scores in zip(test_cases, ranks, strict=True):
            for i, logits in scores.items():
                row = case.pool[i]
                predictions.append(
                    dict(
                        video=held_out,
                        scenario=case.scenario,
                        ocr_index=case.position,
                        pool_index=i + 1,
                        start_s=row["start_s"],
                        end_s=row["end_s"],
                        **logits,
                    )
                )
            trials.extend(
                evaluate_case(held_out, case, scores, limits, held_out_labels, audit)
            )
    write_json(
        output / "folds.json",
        {
            "source_media_sha256": hashes,
            "training_conditions": TRAIN,
            "penalty": PENALTY,
            "feature_sets": MODELS,
            "folds": folds,
            "numpy": np.__version__,
            "code_sha256": {
                p.name: sha256(p)
                for p in [Path(__file__), Path(__file__).with_name("selection_risk.py")]
            },
            "frozen_inputs": frozen["sha256"],
        },
    )
    bound = Counter()
    for row in trials:
        bound[row["scenario"], row["depth"], row["strategy"]] += row["oracle_min_loss"]
    summary = list(summarize(trials))
    for row in summary:
        row["oracle_min_loss"] = bound[row["scenario"], row["depth"], row["strategy"]]
    for file, rows in (
        ("predictions.csv", predictions),
        ("trials.csv", trials),
        ("summary.csv", summary),
    ):
        with (output / file).open("w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=rows[0], lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
    print(
        f"{len(folds)} disjoint folds, {len(predictions)} candidate scores per model, {len(trials)} comparisons."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DATA / "learned-selection")
    parser.add_argument(
        "--audit",
        action="store_true",
        help="Enumerate all feasible subsets to verify the matching bound",
    )
    args = parser.parse_args()
    run(args.output, args.audit)
