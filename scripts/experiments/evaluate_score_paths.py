"""Paired stress tests for score-only timing on two external LIRIS match copies."""

import argparse
import csv
import gzip
import hashlib
import json
from itertools import pairwise
from pathlib import Path

from evaluate_grid import evaluate, intervals, maximum_matching
from score_paths import METHODS, ROOT, decode

CATALOG = ROOT / "docs/data/datasets/wtt-full-matches/broadcast-catalog.csv"
MATCHES = ("budapest-2022-ovtcharov-lebrun", "macao-2023-lebrun-fan")
PHASES = range(0, 60, 5)


def read_json(path):
    return json.loads(path.read_text())


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def disturb(stream, condition, phase=0):
    if condition == "clean":
        return stream
    out = []
    for i, reading in enumerate(stream):
        index = i
        within = (reading["t_s"] - phase) % 60
        if condition == "blackout" and within < 10:
            index = -1
        elif condition == "replay" and within < 4:
            index -= 40
        elif condition == "delay":
            index -= 4
        source = stream[index] if index >= 0 else {"score": None, "visible": False}
        out.append(dict(source, t_s=reading["t_s"]))
    return out


def matches(reference, output, tolerance, require_game=False):
    edges = []
    for row in output:
        distances = [
            (abs(row["end_s"] - item["end_s"]), j)
            for j, item in enumerate(reference)
            if not require_game or row["game"] == item["game"]
        ]
        edges.append([j for error, j in sorted(distances) if error <= tolerance])
    return maximum_matching(edges, len(reference))


def metrics(reference, output, cuts):
    starts = intervals(output)
    assert all(left[1] <= right[0] for left, right in pairwise(starts))
    windows = [
        (left["end_s"], right["start_s"])
        for left, right in pairwise(reference)
        if left["game"] != right["game"]
    ]
    matched_cuts = maximum_matching(
        [[j for j, (a, b) in enumerate(windows) if a <= cut <= b] for cut in cuts],
        len(windows),
    )
    same_game = matches(reference, output, 2, True)
    scores = evaluate(reference, output)
    reference_intervals = intervals(reference)
    half = maximum_matching(
        [
            [
                j
                for j, (a, b) in enumerate(reference_intervals)
                if min(end, b) - max(start, a) >= 0.5 * (b - a)
            ]
            for start, end in starts
        ],
        len(reference),
    )
    return {
        "targets": len(reference),
        "predictions": len(output),
        "hit_1s": len(matches(reference, output, 1)),
        "hit_2s": len(matches(reference, output, 2)),
        "hit_4s": len(matches(reference, output, 4)),
        "hit_2s_same_game": len(same_game),
        "hit_2s_game_and_score": sum(
            output[i]["post"] == reference[j]["post"] for i, j in same_game
        ),
        "half_coverage_matched": len(half),
        "tp_iou03": scores["event_03_tp"],
        "tp_iou05": scores["event_05_tp"],
        "time_tp_s": round(scores["duration_tp_s"], 4),
        "time_fp_s": round(scores["duration_fp_s"], 4),
        "gt_seconds": round(scores["gt_duration_s"], 4),
        "cut_hits": len(matched_cuts),
        "cuts": len(cuts),
        "cut_windows": len(windows),
    }


def summarize(rows):
    total = {}
    for key in rows[0]:
        if key not in {"clip", "phase_s", "condition", "method"}:
            total[key] = sum(row[key] for row in rows)
    n = total["targets"]
    count = total["predictions"]
    result = {
        k: round(v / len({r["phase_s"] for r in rows}), 4) for k, v in total.items()
    }
    result.update(
        recall_2s=round(total["hit_2s"] / n, 6),
        f1_2s=round(2 * total["hit_2s"] / (n + count), 6),
        f1_iou05=round(2 * total["tp_iou05"] / (n + count), 6),
        time_recall=round(total["time_tp_s"] / total["gt_seconds"], 6),
    )
    return result


def reference_rows(path, fps, players, reverse_order):
    raw = read_csv(path)
    rows = [
        {
            "start_s": int(r["debut"]) / fps,
            "end_s": int(r["fin"]) / fps,
            "game": 1 + int(r["set_jA"]) + int(r["set_jB"]),
        }
        for r in raw
    ]
    for row, r in zip(rows, raw, strict=True):
        if r["point_pour"] not in players:
            raise ValueError("Unrecognized point winner")
        post = [
            int(r["score_j" + key]) + (name == r["point_pour"])
            for key, name in zip(("A", "B"), players, strict=True)
        ]
        row["post"] = post[::-1] if reverse_order else post
    assert all(0 <= r["start_s"] < r["end_s"] for r in rows)
    assert all(a["end_s"] <= b["start_s"] for a, b in pairwise(rows))
    return rows


def evaluate_clip(catalog, annotations, inputs, output):
    match_id = catalog["id"]
    clip = match_id.split("-")[0]
    folder = inputs / clip
    extraction = read_json(folder / "extraction.json")
    assert extraction["media_sha256"] == catalog["sha256"]
    media = annotations / catalog["video_path"]
    if media.exists() and digest(media) != catalog["sha256"]:
        raise ValueError(f"Input media changed for {clip}")
    labels = annotations / catalog["annotation_path"]
    source = read_json(annotations / "annotated/manifest.json")
    expected = next(item for item in source["items"] if item["id"] == match_id)
    label_hash = next(
        f["sha256"] for f in expected["file_hashes"] if f["file"] == labels.name
    )
    if digest(labels) != label_hash:
        raise ValueError(f"Annotation checksum mismatch for {clip}")
    # In these two copies the screen lists Ovtcharov and Fan first, respectively.
    reference = reference_rows(
        labels, float(catalog["fps"]), expected["players_AB"], clip == "macao"
    )
    assert len(reference) == int(catalog["score_annotation_rows"])
    assert all(b["end_s"] - a["end_s"] > 4 for a, b in pairwise(reference))
    compressed = folder / "observations.json.gz"
    raw = (
        gzip.decompress(compressed.read_bytes())
        if compressed.exists()
        else (folder / "observations.json").read_bytes()
    )
    stream = json.loads(raw)
    duration = float(catalog["duration_s"])
    assert abs(len(stream) / 2 - duration) < 1 and all(
        row["t_s"] == i / 2 for i, row in enumerate(stream)
    )
    target = output / clip
    target.mkdir(parents=True, exist_ok=True)
    (target / "observations.json.gz").write_bytes(gzip.compress(raw, mtime=0))
    (target / "extraction.json").write_bytes((folder / "extraction.json").read_bytes())
    evidence = {
        "clip": clip,
        "source_id": match_id,
        "label_sha256": digest(labels),
        "observations_sha256": hashlib.sha256(raw).hexdigest(),
        "visible": sum(r["visible"] for r in stream),
        "samples": len(stream),
    }
    records = []
    for condition in ("clean", "blackout", "replay", "delay"):
        phases = PHASES if condition in ("blackout", "replay") else [0]
        for phase in phases:
            cuts, outputs = decode(disturb(stream, condition, phase), duration)
            if condition == "clean":
                evidence["cuts_s"] = cuts
                # Several arms produce the exact same event stream on clean inputs.
                unique = {}
                canonical = {}
                for name, proposals in outputs.items():
                    key = next((k for k, v in unique.items() if v == proposals), name)
                    unique[key] = proposals
                    canonical[name] = key
                evidence["outputs"] = unique
                evidence["stream_for_method"] = canonical
            for method, events in outputs.items():
                records.append(
                    dict(
                        clip=clip,
                        condition=condition,
                        phase_s=phase,
                        method=method,
                        **metrics(reference, events, cuts),
                    )
                )
    (target / "clean.json").write_text(json.dumps(evidence, indent=2) + "\n")
    return records


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "dataset", type=Path, help="Broadcast corpus root with annotated/ subdirectory"
    )
    parser.add_argument("--inputs", type=Path, default=ROOT / "docs/data/score-paths")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    catalog = {row["id"]: row for row in read_csv(CATALOG)}
    rows = []
    for name in MATCHES:
        rows.extend(
            evaluate_clip(catalog[name], args.dataset, args.inputs, args.output)
        )
    with (args.output / "per-condition.csv").open("w", newline="") as out:
        writer = csv.DictWriter(out, list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    totals = {}
    for condition in ("clean", "blackout", "replay", "delay"):
        totals[condition] = {
            m: summarize(
                [r for r in rows if r["condition"] == condition and r["method"] == m]
            )
            for m in METHODS
        }
    (args.output / "summary.json").write_text(json.dumps(totals, indent=2) + "\n")


if __name__ == "__main__":
    main()
