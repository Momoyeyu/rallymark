"""Extract a fixed, label-free observation stream for the 720p transfer study."""

import argparse
import hashlib
import json
import subprocess
import sys
from importlib.metadata import version
from pathlib import Path

import cv2
import numpy as np
import rapidocr_onnxruntime
from rapidocr_onnxruntime import RapidOCR

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "services/algorithm/vendor/ftt/ocr"))
import scoreboard_layout as layout
from run_scoreboard_ocr import read_counter_cells, read_score, score_visible


def locate(video):
    cap = cv2.VideoCapture(str(video))
    samples = []
    try:
        if not cap.isOpened() or (
            cap.get(cv2.CAP_PROP_FRAME_WIDTH),
            cap.get(cv2.CAP_PROP_FRAME_HEIGHT),
        ) != (1280, 720):
            raise ValueError("Expected a 1280 x 720 research copy")
        for time_s in np.arange(2.5, 60, 5):
            cap.set(cv2.CAP_PROP_POS_MSEC, 1000 * time_s)
            ok, frame = cap.read()
            if not ok:
                raise ValueError(f"Missing calibration frame at {time_s}")
            sample = layout.detect_frame_layout(cv2.resize(frame, (1920, 1080)))
            samples.append(dict(time_s=float(time_s), **sample))
    finally:
        cap.release()
    return layout.summarize_layout(samples)


def extract(video, output):
    calibration = locate(video)
    x = calibration["crop_xywh"][0]
    color = calibration["counter_color"]
    print(video.name, x, color, flush=True)
    engine = RapidOCR(intra_op_num_threads=2, inter_op_num_threads=1)
    filters = "fps=2,scale=1920:1080:flags=bilinear," + layout.crop_filter(
        x
    ).removeprefix("fps=2,")
    cmd = [
        "ffmpeg",
        "-v",
        "error",
        "-xerror",
        "-nostdin",
        "-i",
        str(video),
        "-vf",
        filters,
        "-pix_fmt",
        "bgr24",
        "-f",
        "rawvideo",
        "pipe:1",
    ]
    observations = []
    with subprocess.Popen(cmd, stdout=subprocess.PIPE) as process:
        try:
            while frame_bytes := process.stdout.read(120 * 540 * 3):
                frame = np.frombuffer(frame_bytes, np.uint8).reshape(120, 540, 3)
                visible, fraction = score_visible(frame, color)
                score, confidence = read_score(engine, frame) if visible else (None, 0)
                cells = read_counter_cells(engine, frame, color) if visible else {}
                observations.append(
                    dict(
                        t_s=len(observations) / 2,
                        visible=visible,
                        counter_fraction=round(fraction, 4),
                        counter_color=color,
                        score=score,
                        ocr_confidence=round(confidence, 4),
                        **cells,
                    )
                )
                if len(observations) % 500 == 0:
                    print(len(observations), "samples", flush=True)
        finally:
            process.stdout.close()
        if process.wait() or not observations:
            raise RuntimeError("Video decoding failed")
    model_dir = Path(rapidocr_onnxruntime.__file__).parent / "models"
    info = {
        "media_sha256": hashlib.sha256(video.read_bytes()).hexdigest(),
        "calibration": calibration,
        "rapidocr": version("rapidocr-onnxruntime"),
        "runtime": version("onnxruntime"),
        "ffmpeg_filter": filters,
        "models": {
            p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(model_dir.glob("*.onnx"))
        },
    }
    output.mkdir(parents=True, exist_ok=True)
    for name, data in (("observations", observations), ("extraction", info)):
        target = output / (name + ".json")
        temporary = target.with_suffix(".tmp")
        temporary.write_text(json.dumps(data, separators=(",", ":")) + "\n")
        temporary.replace(target)
    print("Complete", len(observations))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    extract(args.video, args.output)
