"""Experimental four-cell scoreboard reader. No event, player or color templates."""

import re
from collections import defaultdict
from itertools import product

import cv2
import numpy as np


def glyphs(region):
    # Keep both contrast polarities. Each candidate is a single glyph.
    foreground = []
    for sign in (1, -1):
        signal = region[sign]
        _, mask = cv2.threshold(signal, 150, 255, cv2.THRESH_BINARY)
        count, _, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
        for x, y, w, h, area in stats[1:count].tolist():
            if not (12 <= h <= 34 and 2 <= w <= 1.1 * h and 0.08 < area / (w * h) <= 1):
                continue
            # Reject characters inside names and logos: score cells have side margins.
            left = mask[y : y + h, max(0, x - 8) : x]
            right = mask[y : y + h, x + w : x + w + 8]
            if left.size and right.size and min(left.mean(), right.mean()) > 35:
                continue
            foreground.append((x + w / 2, y + h / 2, h, sign))
    return foreground


def nearby_pairs(items, max_dx, min_dy, max_dy):
    buckets = defaultdict(list)
    for item in items:
        buckets[int(item[0] // max_dx), int(item[1] // 32)].append(item)
    for item in items:
        x, y = item[:2]
        cx = int(x // max_dx)
        for c in range(cx - 1, cx + 2):
            for r in range(int((y + min_dy) // 32), int((y + max_dy) // 32) + 1):
                for other in buckets.get((c, r), ()):
                    if abs(other[0] - x) <= max_dx and min_dy <= other[1] - y <= max_dy:
                        yield item, other


def proposals(region):
    chars = glyphs(region)
    pairs = []
    for a, b in nearby_pairs(chars, 14, 29, 66):
        x, y, h, sign = a
        u, v, k, other = b
        if sign == other and abs(h - k) <= 5:
            pairs.append(((x + u) / 2, y, v, sign, (h + k) / 2))
    for a, b in nearby_pairs(pairs, 80, -5, 5):
        x, y, z, sign, h = a
        u, v, w, other, k = b
        pitch = (z - y + w - v) / 2
        if not (35 <= u - x <= 80 and 0.8 <= (u - x) / pitch <= 1.65):
            continue
        if abs(z - w) > 5 or abs(h - k) > 7:
            continue
        # Fit a common row geometry while preserving separate foreground polarities.
        top, bottom = round((y + v) / 2), round((z + w) / 2)
        if (
            top < 19
            or bottom + 19 > region[1].shape[0]
            or x < 25
            or u + 25 > region[1].shape[1]
        ):
            continue
        error = (
            abs(y - v)
            + abs(z - w)
            + 0.5 * abs(h - k)
            + 0.15 * abs(u - x - 1.15 * pitch)
        )
        yield (error, round(x), round(u), top, bottom, sign, other)


def cell_image(region, x, y, radius, vertical, sign):
    signal = region[sign][y - vertical : y + vertical, x - radius : x + radius]
    _, mask = cv2.threshold(signal, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    count, labels, stats, centers = cv2.connectedComponentsWithStats(
        mask, connectivity=8
    )
    ink = np.zeros_like(mask)
    for i in range(1, count):
        _, _, width, height, area = stats[i]
        cx, cy = centers[i]
        if (
            2 <= width <= 27
            and 10 <= height <= 34
            and area >= 15
            and abs(cy - vertical) <= 6
            and abs(cx - radius) < radius - 1
        ):
            ink[labels == i] = 255
    x0, y0, w, h = cv2.boundingRect(ink)
    if h < 10 or w < 3 or w > 2.4 * h:
        return None
    glyph = 255 - ink[y0 : y0 + h, x0 : x0 + w]
    padded = cv2.copyMakeBorder(glyph, 5, 5, 5, 5, cv2.BORDER_CONSTANT, value=255)
    return cv2.cvtColor(padded, cv2.COLOR_GRAY2BGR)


def proposals_for_view(frame, view):
    """Generate per-corner hypotheses. Index glyphs spatially before pairing."""
    for ox, oy in product((0, 1020), (0, 810)):
        patch = frame[oy : oy + 270, ox : ox + 900]
        if view == "luma":
            gray = cv2.cvtColor(patch, cv2.COLOR_BGR2GRAY)
            region = {1: gray, -1: 255 - gray}
        else:
            region = {1: patch.min(axis=2), -1: 255 - patch.max(axis=2)}
        for error, x, u, y, z, left, right in sorted(proposals(region))[:16]:
            radius = min(round(0.46 * (u - x)), 25)
            vertical = min(round(0.43 * (z - y)), 19)
            cells = [
                cell_image(region, col, row, radius, vertical, polarity)
                for col, polarity in ((x, left), (u, right))
                for row in (y, z)
            ]
            if all(c is not None for c in cells):
                yield error, [x + ox, u + ox, y + oy, z + oy], cells


def predict(frame, recognizer):
    height, width = frame.shape[:2]
    if (width, height) != (1920, 1080):
        raise ValueError("Expected 1080p frame")

    hypotheses = [
        (view, *hypothesis)
        for view in ("luma", "extrema")
        for hypothesis in proposals_for_view(frame, view)
    ]
    predictions = {"luma": None, "extrema": None, "combined": None}
    if not hypotheses:
        return predictions
    texts, _ = recognizer([c for _, _, _, cells in hypotheses for c in cells])
    for index, (view, error, box, _) in enumerate(hypotheses):
        reads = texts[4 * index : 4 * index + 4]
        if any(not re.fullmatch(r"[0-9]{1,2}", value) for value, _ in reads):
            continue
        a, b, c, d = [int(value) for value, _ in reads]
        if max(a, b) > 4 or (max(c, d) > 11 and abs(c - d) > 2):
            continue
        low = min(float(confidence) for _, confidence in reads)
        quality = low - 0.01 * error
        for arm in (view, "combined"):
            current = predictions[arm]
            if low >= 0.5 and (current is None or quality > current["quality"]):
                predictions[arm] = {
                    "geometry": box,
                    "games": f"{a}:{b}",
                    "points": f"{c}:{d}",
                    "quality": round(quality, 5),
                }
    return predictions
