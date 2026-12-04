from pathlib import Path
from types import SimpleNamespace

from rallymark_algorithm.runner import fuse_predictions

FTT = Path(__file__).resolve().parents[1] / "vendor/ftt"


def observations(*states):
    return [
        {"t_s": time + 0.5 * index, "score": list(score), "ocr_confidence": 0.98, "visible": True}
        for time, score in states
        for index in range(3)
    ]


def fuse(rows, tad=(), enabled=True):
    config = {
        "multi_game": enabled,
        "tad_top_k": 20,
        "nearby_seconds": 5,
        "score_filter": True,
        "score_confidence": 0.9,
        "ocr_lookback_seconds": 5.25,
    }
    return fuse_predictions(SimpleNamespace(ftt_root=FTT), config, list(tad), [], 100, rows)


def test_a_confirmed_reset_runs_fusion_per_game_on_original_clock():
    rows = observations(
        (6, (9, 6)),
        (13, (10, 6)),
        (19, (11, 6)),
        (43, (0, 0)),
        (52, (1, 0)),
        (64, (1, 1)),
        (77, (2, 1)),
    )
    result = fuse(rows, [{"start_s": 25, "end_s": 49, "score": 0.91}])
    assert [game["terminal_score_top_bottom"] for game in result["games"]] == [[11, 6], None]
    assert result["games"][0]["starts_at_zero"] is False
    assert result["games"][1]["starts_at_zero"] is True
    assert {row["game_index"] for row in result["rallies"]} == {1, 2}
    cut = result["games"][1]["start_s"]
    assert 19 <= cut <= 43
    assert all(
        row["end_s"] <= cut if row["game_index"] == 1 else row["start_s"] >= cut for row in result["rallies"]
    )


def test_missed_terminal_can_split_after_sustained_new_scoring():
    rows = observations(
        (6, (8, 7)),
        (14, (9, 7)),
        (24, (10, 7)),
        (52, (0, 0)),
        (63, (0, 1)),
        (80, (1, 1)),
    )
    result = fuse(rows)
    assert len(result["games"]) == 2
    assert result["games"][0]["terminal_score_top_bottom"] is None


def test_an_old_score_seen_during_replay_does_not_create_a_game():
    rows = observations(
        (6, (8, 7)),
        (14, (9, 7)),
        (24, (10, 7)),
        (36, (0, 0)),
        (43, (1, 0)),
        (53, (10, 8)),
        (63, (11, 8)),
    )
    assert fuse(rows) == fuse(rows, enabled=False)


def test_first_visible_point_in_a_confirmed_new_game_is_not_an_observed_boundary():
    rows = observations(
        (6, (9, 6)),
        (13, (10, 6)),
        (19, (11, 6)),
        (43, (0, 1)),
        (52, (1, 1)),
        (64, (2, 1)),
    )
    result = fuse(rows)
    first = next(row for row in result["rallies"] if row["game_index"] == 2)
    assert 30 < first["end_s"] < 43
    assert first["score_status"] != "observed"


def test_terminal_frame_before_the_point_digits_disappear_is_retained():
    rows = observations(
        (6, (9, 6)),
        (13, (10, 6)),
        (43, (0, 0)),
        (52, (1, 0)),
        (64, (1, 1)),
    )
    rows[6:6] = [
        {"t_s": 19, "score": [11, 6], "ocr_confidence": 0.98, "visible": True},
        *[{"t_s": t, "score": None, "ocr_confidence": 0, "visible": True} for t in (20, 21, 22, 23)],
    ]
    result = fuse(rows)
    assert result["games"][0]["terminal_score_top_bottom"] == [11, 6]


def test_close_score_updates_keep_separate_ocr_rallies():
    rows = observations(
        (6, (9, 6)),
        (13, (10, 6)),
        (19, (11, 6)),
        (43, (0, 0)),
        (52, (1, 0)),
        (55.5, (1, 1)),
        (64, (2, 1)),
    )
    game = fuse(rows)["games"][1]
    assert game["rally_count"] == 3
