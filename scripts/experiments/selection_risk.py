"""Stress-test deletion decisions on frozen single-game rally proposals."""

import argparse
import csv
from bisect import bisect_right
from collections import defaultdict
from itertools import pairwise
from pathlib import Path
from statistics import mean

from evaluate_grid import (
    ROOT,
    evaluate,
    intervals,
    maximum_matching,
    sha256,
    write_json,
)
from score_ablation import ARCHIVE, DATA, DATASET, conditions, load, load_index, replay
from search_extended import POST, POST_PATH

LENGTHS = (1, 2, 4)
DEPTHS = (0, 1, 2, 4)


def perturbations(ocr, readings, confidence):
    """Apply the same intervention positions across all corruption conditions."""
    yield "clean", 0, ocr, readings
    rules = POST.score_module()
    steps = [rules._transition(row, confidence) for row in ocr]
    changes = [row["score_change_s"] for row in ocr]
    for j in range(1, len(ocr) - max(LENGTHS) - 1):
        window = steps[j - 1 : j + max(LENGTHS) + 2]
        if not all(step and not step["first"] for step in window):
            continue
        if any(a["post"] != b["pre"] for a, b in pairwise(window)):
            continue
        for length in LENGTHS:
            end = j + length
            observed = [
                r for r in readings if not changes[j] <= r["t_s"] < changes[end]
            ]
            yield f"missing_{length}", j + 1, ocr[:j] + ocr[end:], observed

        for length in (*LENGTHS, "tail"):
            end = len(ocr) - 1 if length == "tail" else j + length
            # One missing update, then a stale graphics feed one point behind.
            # Times, visibility and geometry at the subsequent updates stay fixed.
            delayed = []
            for k in range(j + 1, end + 1):
                delayed.append(
                    ocr[k]
                    | {
                        "score": 1.0,
                        "pre_score_kuai_nina": ocr[k - 1]["pre_score_kuai_nina"],
                        "post_score_top_bottom": ocr[k - 1]["post_score_top_bottom"],
                    }
                )
            stale = []
            for r in readings:
                k = bisect_right(changes, r["t_s"]) - 1
                if j <= k <= end and r["score"] is not None:
                    r = r | {
                        "score": ocr[k - 1]["post_score_top_bottom"],
                        "ocr_confidence": 1.0,
                    }
                stale.append(r)
            yield f"stale_{length}", j + 1, ocr[:j] + delayed + ocr[end + 1 :], stale


def supported(anchors, indices, position, depth):
    """Require extra contiguous score transitions around an existing deletion."""
    right = bisect_right(indices, position)
    lo = right - 1 - depth if right else 0
    hi = right + depth + 1 if right < len(anchors) else right
    if lo < 0 or hi > len(anchors):
        return False
    return all(a["post"] == b["pre"] for a, b in pairwise(anchors[lo:hi]))


def retention_sets(result):
    # Restore discarded rows *after* absorption so all selectors use identical spans.
    rows = sorted(
        result["rallies"] + result["score_constraints"]["discarded"],
        key=lambda r: r["start_s"],
    )
    indices = [i for i, row in enumerate(rows) if "score_evidence" in row]
    anchors = [rows[i]["score_evidence"] for i in indices]
    eligible = [i for i, r in enumerate(rows) if "score_evidence" not in r]
    order = {
        "confidence": sorted(eligible, key=lambda i: rows[i]["score"]),
        "tad": sorted(eligible, key=lambda i: rows[i]["tad_score"] or 0),
    }
    all_ids = set(range(len(rows)))
    yield "keep_all", -1, rows
    previous = set()
    for depth in DEPTHS:
        removed = {
            i
            for i, r in enumerate(rows)
            if "drop_reason" in r
            and (not depth or supported(anchors, indices, i, depth))
        }
        kept = all_ids - removed
        assert previous <= kept
        previous = kept
        selected = [rows[i] for i in sorted(kept)]
        if not depth:
            assert selected == result["rallies"]
        yield "context", depth, selected
        for baseline, rank in order.items():
            keep = all_ids - set(rank[: len(removed)])
            assert len(keep) == len(kept)
            yield baseline, depth, [rows[i] for i in sorted(keep)]


def metrics(gt, selected):
    truth = intervals(gt)
    edges = [
        [
            j
            for j, (a, b) in enumerate(truth)
            if min(end, b) - max(start, a) >= (b - a) / 2
        ]
        for start, end in intervals(selected)
    ]
    score = evaluate(gt, selected)
    return {
        "matches": len(maximum_matching(edges, len(gt))),
        "covered": len({j for group in edges for j in group}),
        "unmatched03": score["event_03_fp"],
        "gt_s": score["duration_tp_s"],
    }


def trial(video, scenario, position, gt, result):
    previous = {}
    for strategy, depth, selected in retention_sets(result):
        score = metrics(gt, selected)
        if strategy == "keep_all":
            base = score
            total = len(selected)
        if strategy in previous:
            assert score["matches"] >= previous[strategy]
        previous[strategy] = score["matches"]
        yield {
            "video": video,
            "scenario": scenario,
            "ocr_index": position,
            "strategy": strategy,
            "depth": depth,
            "gt": len(gt),
            "pool": total,
            "removed": total - len(selected),
            "base_matches": base["matches"],
            "base_fp03": base["unmatched03"],
            "lost_matches": base["matches"] - score["matches"],
            "lost_covered": base["covered"] - score["covered"],
            "lost_gt_s": round(base["gt_s"] - score["gt_s"], 6),
            "fp03_reduction": base["unmatched03"] - score["unmatched03"],
        }


def summarize(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[row["scenario"], row["strategy"], row["depth"]].append(row)
    for (scenario, strategy, depth), group in groups.items():
        by_video = defaultdict(list)
        for r in group:
            by_video[r["video"]].append(r["lost_matches"] / r["gt"])
        yield {
            "scenario": scenario,
            "strategy": strategy,
            "depth": depth,
            "trials": len(group),
            "trials_with_loss": sum(r["lost_matches"] > 0 for r in group),
            "mean_video_risk": round(mean(mean(v) for v in by_video.values()), 8),
            **{
                k: round(sum(row[k] for row in group), 6)
                for k in [
                    "pool",
                    "base_matches",
                    "base_fp03",
                    "removed",
                    "lost_matches",
                    "lost_covered",
                    "lost_gt_s",
                    "fp03_reduction",
                ]
            },
        }


def run(output):
    index = load_index()
    config = conditions(index)["original_on"]
    trials = []
    for video in load(index, f"{DATASET}/dataset.json")["videos"]:
        key = video["id"]
        folder = f"{ARCHIVE}/raw/{key}"
        tad = load(index, f"{folder}/tad/predictions.json")["rallies"]
        ocr = load(index, f"{folder}/ocr/predictions.json")["rallies"]
        readings = load(index, f"{folder}/ocr/observations.json")
        gt = load(index, f"{DATASET}/gt/{key}.json")["rallies"]
        for name, pos, events, samples in perturbations(
            ocr, readings, config["score_confidence"]
        ):
            result = replay(tad, events, samples, video["duration_s"], config)
            if name == "clean":
                assert result == load(index, f"{ARCHIVE}/predictions/{key}.json")
            trials.extend(trial(key, name, pos, gt, result))
    output.mkdir(parents=True, exist_ok=True)
    for filename, records in (
        ("trials.csv", trials),
        ("summary.csv", list(summarize(trials))),
    ):
        with (output / filename).open("w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=records[0], lineterminator="\n")
            writer.writeheader()
            writer.writerows(records)
    write_json(
        output / "protocol.json",
        {
            "settings": config,
            "missing_lengths": LENGTHS,
            "stale_lengths": [*LENGTHS, "tail"],
            "context_depths": DEPTHS,
            "sha256": {
                str(path.relative_to(ROOT)): sha256(path)
                for path in [
                    DATA / "artifacts.json",
                    POST_PATH,
                    POST_PATH.with_name("ftt_score_rules.py"),
                    *(
                        Path(__file__).resolve().with_name(name)
                        for name in [
                            "evaluate_grid.py",
                            "score_ablation.py",
                            "selection_risk.py",
                        ]
                    ),
                ]
            },
        },
    )
    print(f"{len(trials)} selector evaluations, including equal-budget controls.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DATA / "selection-risk")
    run(parser.parse_args().output)
