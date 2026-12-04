from pathlib import Path
from types import SimpleNamespace

from rallymark_algorithm.runner import fuse_predictions

FTT = Path(__file__).resolve().parents[1] / "vendor/ftt"
CONFIG = {"multi_game": True, "tad_top_k": 20, "nearby_seconds": 5, "ocr_lookback_seconds": 5.25}


def readings(*points):
    return [
        {
            "t_s": at + 0.5 * repeat,
            "score": list(score) if score else None,
            "ocr_confidence": 0.97,
            "game_wins": list(wins),
            "game_wins_confidence": 0.98,
        }
        for at, score, wins, repeats in points
        for repeat in range(repeats)
    ]


def fuse(observations, tad=None, config=CONFIG):
    return fuse_predictions(SimpleNamespace(ftt_root=FTT), config, tad or [], [], 100, observations)


def test_win_counter_and_low_point_progression_confirm_a_new_game():
    observations = readings(
        (8, (10, 6), (0, 0), 3),
        (15, (11, 6), (1, 0), 1),
        (15.5, None, (1, 0), 5),
        (30, (0, 1), (1, 0), 3),
        (34, (1, 1), (1, 0), 3),
        (43, (2, 1), (1, 0), 3),
        (52, (6, 1), (1, 0), 3),
        (58, (7, 4), (1, 0), 3),
        (66, (8, 7), (1, 0), 3),
        (73, (10, 7), (1, 0), 3),
        (93, (11, 7), (2, 0), 1),
        (93.5, None, (2, 0), 5),
    )
    result = fuse(observations, [{"start_s": 20.0, "end_s": 28.0, "score": 0.2}])
    games = result["games"]
    assert len(games) == 2
    cut = games[1]["start_s"]
    assert 15 < cut < 20
    assert [g["terminal_score_top_bottom"] for g in games] == [[11, 6], [11, 7]]
    assert {r["game_index"] for r in result["rallies"]} == {1, 2}
    assert sum(r["game_index"] == 2 for r in result["rallies"]) == 4
    assert next(r for r in result["rallies"] if r["game_index"] == 2)["start_s"] == 20


def test_transient_old_score_without_new_game_evidence_preserves_legacy():
    observations = readings(
        (8, (8, 6), (0, 0), 3),
        (14, (9, 6), (0, 0), 3),
        (18, (0, 0), (1, 0), 1),
        (30, (10, 6), (0, 0), 3),
    )
    assert fuse(observations) == fuse(observations, config=CONFIG | {"multi_game": False})


def test_visible_terminal_keeps_next_serve_in_new_game_when_win_counter_lags():
    observations = readings(
        (8, (10, 6), (0, 0), 3),
        (15, (11, 6), (0, 0), 1),
        (25, None, (1, 0), 5),
        (30, (0, 1), (1, 0), 3),
        (36, (1, 1), (1, 0), 3),
    )
    result = fuse(observations, [{"start_s": 20, "end_s": 28, "score": 0.2}])
    assert 15 < result["games"][1]["start_s"] < 20
    assert result["games"][0]["terminal_score_top_bottom"] == [11, 6]
    assert next(r for r in result["rallies"] if r["game_index"] == 2)["start_s"] == 20


def test_first_readable_counter_can_confirm_the_observed_terminal_before_it():
    observations = readings(
        (8, (10, 6), (0, 0), 3),
        (15, (11, 6), (1, 0), 1),
        (15.5, None, (1, 0), 4),
        (29, (0, 1), (1, 0), 3),
        (35, (1, 1), (1, 0), 3),
    )
    for row in observations[:3]:
        del row["game_wins"]
    result = fuse(observations)
    assert len(result["games"]) == 2
    assert result["games"][0]["terminal_score_top_bottom"] == [11, 6]
