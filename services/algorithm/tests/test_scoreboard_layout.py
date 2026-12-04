import importlib.util
from pathlib import Path

import pytest

pytest.importorskip("cv2")
np = pytest.importorskip("numpy")

path = Path(__file__).resolve().parents[1] / "vendor/ftt/ocr/scoreboard_layout.py"
spec = importlib.util.spec_from_file_location("scoreboard_layout", path)
layout = importlib.util.module_from_spec(spec)
spec.loader.exec_module(layout)


@pytest.mark.parametrize(("color", "bgr"), [("magenta", (180, 20, 200)), ("red", (24, 18, 180))])
def test_counter_layout_keeps_the_same_crop_for_each_supported_color(color, bgr):
    image = np.zeros((1080, 1920, 3), dtype=np.uint8)
    x = 37
    image[930:1025, x + 415 : x + 468] = bgr
    sample = layout.detect_frame_layout(image)
    assert sample["counter_color"] == color
    assert sample["x"] == x
    result = layout.summarize_layout([sample] * 3)
    assert result["accepted"]
    assert result["crop_xywh"] == [x, 915, 540, 120]
