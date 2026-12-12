"""Replay the score ablation using only versioned, frozen observations."""

import argparse
import csv
import json
from collections import Counter
from pathlib import Path

from evaluate_grid import (
    ROOT,
    aggregate,
    evaluate,
    intersection_duration,
    intervals,
    sha256,
    union,
    write_json,
)
from search_extended import POST, POST_PATH
from search_guarded import positive_intersection, previous_positive_loss

DATA = ROOT / "docs/data"
ARCHIVE = "rally-detection/c836c83/score-constraints"
DATASET = "datasets/six-match"


def load_index():
    entries = json.loads((DATA / "artifacts.json").read_text())
    return {item["logical_path"]: item for item in entries}


def load(index, key):
    entry = index[key]
    path = DATA / entry["path"]
    if sha256(path) != entry["sha256"]:
        raise ValueError(f"Archived input failed verification: {key}")
    return json.loads(path.read_text())


def rounded(record):
    """Normalize the last few bits affected by Python's float summation order."""
    if isinstance(record, dict):
        return {key: rounded(value) for key, value in record.items()}
    if isinstance(record, float):
        return round(record, 9)
    return record


def replay(tad, ocr, observations, duration, settings):
    options = settings.copy()
    lookback = options.pop("lookback_s")
    if lookback != 4.5:
        ocr = [
            row | {"start_s": round(max(0, row["end_s"] - lookback), 3)} for row in ocr
        ]
    return POST.postprocess(
        tad, ocr, video_duration_s=duration, score_observations=observations, **options
    )


def conditions(index):
    original = load(index, f"{ARCHIVE}/best_config.json") | {"lookback_s": 4.5}
    newer = load(index, "media/df59cc9/original-input-parity.json")["snapshot"]
    sensitivity = {key: newer[key] for key in original if key in newer}
    sensitivity.update(
        top_k=newer["tad_top_k"], lookback_s=newer["ocr_lookback_seconds"]
    )
    return {
        "original_off": original | {"score_filter": False},
        "original_on": original,
        "no_edges": original | {"edge_window_s": 0},
        "no_absorption": original | {"fragment_gap_s": 0},
        "no_edges_or_absorption": original | {"edge_window_s": 0, "fragment_gap_s": 0},
        "sensitivity_off": sensitivity | {"score_filter": False},
        "sensitivity_on": sensitivity,
    }


def verify_archived_output(index, video_id, ocr_version, condition, result):
    if condition == "original_off":
        baseline = "previous" if ocr_version == "ocr_before" else "fixed_ocr"
        recorded = load(index, f"{ARCHIVE}/baselines/{baseline}/{video_id}.json")
        if recorded["rallies"] != result["rallies"]:
            raise ValueError(f"Baseline mismatch: {video_id}/{baseline}")
    if (
        ocr_version == "ocr"
        and condition == "original_on"
        and result != load(index, f"{ARCHIVE}/predictions/{video_id}.json")
    ):
        raise ValueError(f"Full prediction mismatch: {video_id}")


def changed_coverage(gt, before, after):
    old, new = union(intervals(before)), union(intervals(after))
    for number, bounds in enumerate(intervals(gt), 1):
        prior = positive_intersection([bounds], old)
        current = positive_intersection([bounds], new)
        lost = previous_positive_loss(prior, new)
        gained = previous_positive_loss(current, old)
        if max(lost, gained) > 1e-8:
            yield {
                "gt_index": number,
                "start_s": bounds[0],
                "end_s": bounds[1],
                "before_s": intersection_duration([bounds], old),
                "after_s": intersection_duration([bounds], new),
                "lost_s": lost,
                "gained_s": gained,
            }


def compare(video, gt, base, result):
    before, after = base["rallies"], result["rallies"]
    if result["rallies_before_scores"] != before:
        raise ValueError(f"Different input intervals in paired comparison: {video}")
    events = result["score_constraints"]
    discarded = events["discarded"]
    # Tail-to-tail merges also retain original_indices, outside merged_fragments.
    groups = [r["original_indices"] for r in after + discarded]
    if sorted(i for group in groups for i in group) != list(range(1, len(before) + 1)):
        raise ValueError(f"Unaccounted interval change: {video}")
    changes = list(changed_coverage(gt, before, after))
    return {
        "merged_count": sum(len(group) - 1 for group in groups),
        "drop_counts": dict(Counter(row["drop_reason"] for row in discarded)),
        "lost_s": sum(row["lost_s"] for row in changes),
        "gained_s": sum(row["gained_s"] for row in changes),
        "discarded_gt_intersection_s": intersection_duration(
            union(intervals(gt)), union(intervals(discarded))
        ),
        "changes": changes,
    }


def run(output):
    index = load_index()
    configs = conditions(index)
    videos = load(index, f"{DATASET}/dataset.json")["videos"]
    scores, pairs, details = [], [], []
    for video in videos:
        key = video["id"]
        folder = f"{ARCHIVE}/raw/{key}"
        tad = load(index, f"{folder}/tad/predictions.json")["rallies"]
        gt = load(index, f"{DATASET}/gt/{key}.json")["rallies"]
        if len(tad) != 200 or len(gt) != video["gt_count"]:
            raise ValueError(f"Unexpected sample size: {key}")
        for version in ("ocr_before", "ocr"):
            ocr = load(index, f"{folder}/{version}/predictions.json")
            observations = load(index, f"{folder}/{version}/observations.json")
            if ocr["metadata"]["assumed_rally_duration_s"] != 4.5:
                raise ValueError(f"Unexpected OCR timing: {key}")
            results = {}
            for name, config in configs.items():
                if version == "ocr_before" and not name.startswith("original_"):
                    continue
                result = replay(
                    tad, ocr["rallies"], observations, video["duration_s"], config
                )
                verify_archived_output(index, key, version, name, result)
                results[name] = result
                metrics = evaluate(gt, result["rallies"])
                scores.append(
                    {"video_id": key, "ocr": version, "condition": name, **metrics}
                )
            for name, result in results.items():
                if not configs[name]["score_filter"]:
                    continue
                baseline = (
                    "sensitivity_off" if name == "sensitivity_on" else "original_off"
                )
                audit = compare(key, gt, results[baseline], result)
                pair = {
                    "video_id": key,
                    "ocr": version,
                    "condition": name,
                    "baseline": baseline,
                }
                details.extend(pair | change for change in audit.pop("changes"))
                pairs.append(rounded(pair | audit))
    summary = []
    for version, name in dict.fromkeys((s["ocr"], s["condition"]) for s in scores):
        rows = [
            {k: v for k, v in row.items() if k not in ("ocr", "condition")}
            for row in scores
            if row["ocr"] == version and row["condition"] == name
        ]
        summary.append(
            {"ocr": version, "condition": name, **rounded(aggregate(rows)["pooled"])}
        )
    write_json(
        output / "summary.json",
        {
            "settings": configs,
            "file_sha256": {
                str(path.relative_to(ROOT)): sha256(path)
                for path in (
                    DATA / "artifacts.json",
                    POST_PATH,
                    POST_PATH.with_name("ftt_score_rules.py"),
                    Path(__file__).with_name("evaluate_grid.py").resolve(),
                )
            },
            "pooled": summary,
            "paired_against_filter_off": pairs,
        },
    )
    for filename, records in (
        ("per-video.csv", scores),
        ("changed-coverage.csv", details),
    ):
        with (output / filename).open("w", newline="") as stream:
            writer = csv.DictWriter(
                stream, fieldnames=list(records[0]), lineterminator="\n"
            )
            writer.writeheader()
            for row in records:
                writer.writerow(rounded(row))
    print(f"{len(scores)} clip conditions; {len(pairs)} paired contrasts verified.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DATA / "score-ablation")
    run(parser.parse_args().output)
