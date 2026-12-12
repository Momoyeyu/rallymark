"""Audit the released scoreboard locator on new broadcasts, independently of TAD."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import subprocess
import sys
from importlib import import_module
from importlib.metadata import version
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
CATALOG = ROOT / "docs/data/datasets/wtt-full-matches/broadcast-catalog.csv"
VENDOR = ROOT / "services/algorithm/vendor/ftt"
sys.path.insert(0, str(VENDOR / "ocr"))
layout = import_module("scoreboard_layout")


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def selected():
    with CATALOG.open(encoding="utf-8-sig") as stream:
        rows = [row for row in csv.DictReader(stream) if row["cohort"] == "new"]
    assert len(rows) == len({r["sha256"] for r in rows}) == 31
    return rows


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    )


def extract(dataset, cache):
    # Pass only media paths into the original locator. Lock every prediction
    # before using a single annotated verification timestamp.
    cache.mkdir(parents=True, exist_ok=True)
    predictions = {}
    rows = selected()
    for row in rows:
        movie = dataset / row["video_path"]
        if digest(movie) != row["sha256"]:
            raise ValueError(f"Media digest mismatch for {row['id']}")
        res = layout.detect_video_layout(movie)
        predictions[row["id"]] = res
        print(
            row["id"],
            res["accepted"],
            res["crop_xywh"],
            res["counter_color"],
            flush=True,
        )
    save(
        cache / "layouts.json",
        {
            "catalog_sha256": digest(CATALOG),
            "locator_sha256": digest(Path(layout.__file__)),
            "opencv": cv2.__version__,
            "numpy": np.__version__,
            "predictions": predictions,
        },
    )
    for row in rows:
        for frame_id, time_s in frame_times(row).items():
            target = cache / f"{frame_id}.png"
            subprocess.run(
                [
                    "ffmpeg",
                    "-nostdin",
                    "-y",
                    "-v",
                    "error",
                    "-threads",
                    "2",
                    "-ss",
                    str(time_s),
                    "-i",
                    str(dataset / row["video_path"]),
                    "-frames:v",
                    "1",
                    str(target),
                ],
                check=True,
            )


def frame_times(row):
    # Draw one non-calibration frame from each half, including breaks and replays.
    times = {row["id"]: float(row["scoreboard_verified_at_s"])}
    for index in range(2):
        token = f"layout-v1/{row['id']}/{index}".encode()
        unit = int.from_bytes(hashlib.sha256(token).digest()[:8], "big") / 2**64
        time = 60 + (float(row["duration_s"]) - 61) * (index + unit) / 2
        times[f"{row['id']}-{index}"] = round(time, 3)
    return times


def cropped(frame, x):
    if x < 0:
        frame = cv2.copyMakeBorder(frame, 0, 0, -x, 0, cv2.BORDER_CONSTANT)
        x = 0
    return frame[
        layout.CROP_Y : layout.CROP_Y + layout.CROP_HEIGHT, x : x + layout.CROP_WIDTH
    ]


def geometry_margin(ref, x):
    # A nonnegative margin puts all four manually marked centers inside
    # the four respective production OCR cells, with the given clearance.
    left_top = int(ref["top_y"]) - layout.CROP_Y
    left_bottom = int(ref["bottom_y"]) - layout.CROP_Y
    return min(
        min(value - lo, hi - 1 - value)
        for value, lo, hi in [
            (int(ref["games_x"]) - x, 421, 464),
            (int(ref["points_x"]) - x, 470, 531),
            (left_top, 16, 54),
            (left_bottom, 59, 104),
        ]
    )


def oracle_crop(frame, ref):
    # Diagnostic only: translate the two rows and columns without rescaling.
    x = int(ref["games_x"]) - 442
    y = int(ref["top_y"]) - 35
    bordered = cv2.copyMakeBorder(frame, 0, 0, max(-x, 0), 0, cv2.BORDER_CONSTANT)
    x = max(0, x)
    return bordered[y : y + layout.CROP_HEIGHT, x : x + layout.CROP_WIDTH]


def pair_label(readings):
    return ":".join(map(str, readings[0].score)) if readings else None


def recognize(ocr, reader, rules, games, crop, color, bypass=False):
    visible, support = reader.score_visible(crop, color)
    row = {
        "counter_color": color,
        "t_s": 0,
        "visible": bool(visible),
        "counter_fraction": round(float(support), 6),
    }
    if visible or bypass:
        score, confidence = reader.read_score(ocr, crop)
        row.update(score=score, ocr_confidence=round(confidence, 4))
        row.update(reader.read_counter_cells(ocr, crop, color))
    row["points_read"] = pair_label(list(games.point_reads([row], rules)))
    row["games_read"] = pair_label(list(games.game_reads([row], rules)))
    row.pop("t_s")  # The frame timestamp is stored once outside the read variants.
    return row


def evaluate(cache, out):
    sys.path.insert(0, str(ROOT / "services/algorithm/src"))
    sys.path.insert(0, str(VENDOR / "code"))
    reader = import_module("run_scoreboard_ocr")
    rules = import_module("ftt_score_rules")
    games = import_module("rallymark_algorithm.scoreboard_games")
    rapidocr_onnxruntime = import_module("rapidocr_onnxruntime")

    meta = json.loads((cache / "layouts.json").read_text())
    assert meta["catalog_sha256"] == digest(CATALOG)
    assert meta["locator_sha256"] == digest(Path(layout.__file__))
    with (ROOT / "docs/data/layout-audit/reference.csv").open() as file:
        references = {r["id"]: r for r in csv.DictReader(file)}
    rows = selected()
    assert set(references) == set(meta["predictions"]) == {r["id"] for r in rows}

    models = Path(rapidocr_onnxruntime.__file__).parent / "models"
    expected = json.loads((VENDOR / "SHA256_MANIFEST.json").read_text())
    hashes = {f.name: digest(f) for f in sorted(models.glob("*.onnx"))}
    assert len(hashes) == 3
    for name, checksum in hashes.items():
        assert expected["ocr/models/" + name]["sha256"] == checksum
    ocr = reader.RapidOCR(
        intra_op_num_threads=4,
        inter_op_num_threads=1,
        det_use_cuda=False,
        cls_use_cuda=False,
        rec_use_cuda=False,
    )
    metadata = {
        "reader": digest(Path(reader.__file__)),
        "rules": digest(Path(rules.__file__)),
        "game_parser": digest(Path(games.__file__)),
        "models": hashes,
        "packages": {
            s: version(s)
            for s in ("onnx", "onnxruntime", "rapidocr-onnxruntime", "numpy")
        },
        "opencv": cv2.__version__,
    }
    with (ROOT / "docs/data/layout-audit/natural-reference.csv").open() as file:
        natural = {f"{r['id']}-{r['index']}": r for r in csv.DictReader(file)}
    assert len(natural) == 2 * len(rows)
    observations, details = {}, []

    def compare_gate(crop, color):
        ungated = recognize(ocr, reader, rules, games, crop, color, True)
        if ungated["visible"]:
            return ungated, ungated
        return recognize(ocr, reader, rules, games, crop, color), ungated

    for row in rows:
        key = row["id"]
        loc = meta["predictions"][key]
        x = loc["crop_xywh"][0]
        color = loc["counter_color"]
        ref = references[key]
        for frame_id, time_s in frame_times(row).items():
            frame = cv2.imread(str(cache / (frame_id + ".png")))
            assert frame.shape == (1080, 1920, 3), frame_id
            reads = {
                "fixed": recognize(
                    ocr,
                    reader,
                    rules,
                    games,
                    cropped(frame, layout.BASELINE_X),
                    "magenta",
                )
            }
            reads["auto"], reads["auto_ungated"] = compare_gate(
                cropped(frame, x), color
            )
            reads["centered"], reads["centered_ungated"] = compare_gate(
                oracle_crop(frame, ref), color
            )
            observations[frame_id] = {
                "time_s": time_s,
                "frame_sha256_bgr": hashlib.sha256(frame.tobytes()).hexdigest(),
                "reads": reads,
            }
            if frame_id == key:
                points_gt = row["scoreboard_sample_points"]
                games_gt = f"{ref['games_top']}:{ref['games_bottom']}"
            else:
                label = natural[frame_id]
                assert time_s == float(label["time_s"])
                points_gt, games_gt = label["points"], label["games"]
            for method, read in reads.items():
                crop_x = x
                if method == "fixed":
                    crop_x = layout.BASELINE_X
                if method.startswith("centered"):
                    crop_x = int(ref["games_x"]) - 442
                margin = None
                if frame_id == key and not method.startswith("centered"):
                    margin = geometry_margin(ref, crop_x)
                details.append(
                    {
                        "id": key,
                        "frame_id": frame_id,
                        "sample": "qa" if frame_id == key else "natural",
                        "method": method,
                        "crop_x": crop_x,
                        "accepted": loc["accepted"]
                        if method.startswith("auto")
                        else None,
                        "color": read["counter_color"],
                        "margin_px": margin,
                        "visible": read["visible"],
                        "points_read": read["points_read"],
                        "games_read": read["games_read"],
                        "points_correct": read["points_read"] == points_gt
                        if points_gt
                        else None,
                        "games_correct": read["games_read"] == games_gt
                        if games_gt
                        else None,
                    }
                )

    save(out / "layouts.json", meta)
    save(
        out / "single-frame.json",
        {"environment": metadata, "observations": observations},
    )
    with (out / "evaluation.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(
            stream, fieldnames=list(details[0]), lineterminator="\n"
        )
        writer.writeheader()
        writer.writerows(details)
    for sample in ("qa", "natural"):
        for method in ("fixed", "auto", "auto_ungated", "centered", "centered_ungated"):
            records = [
                r for r in details if r["method"] == method and r["sample"] == sample
            ]
            valid = [r for r in records if r["points_correct"] is not None]
            absent = [r for r in records if r["points_correct"] is None]
            print(
                sample,
                method,
                "positive",
                len(valid),
                "points",
                sum(r["points_correct"] for r in valid),
                "both",
                sum(r["points_correct"] and r["games_correct"] for r in valid),
                "misread",
                sum(bool(r["points_read"]) and not r["points_correct"] for r in valid),
                "false activation",
                sum(bool(r["points_read"]) for r in absent),
                "/",
                len(absent),
            )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if not (args.dataset or args.out):
        parser.error("Supply --dataset for extraction, --out for scoring, or both")
    if args.dataset:
        extract(args.dataset, args.cache)
    if args.out:
        evaluate(args.cache, args.out)


if __name__ == "__main__":
    main()
