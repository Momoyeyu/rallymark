"""Scoreboard-based game boundaries on the original video clock."""

from bisect import bisect_right
from itertools import groupby, pairwise
from statistics import median
from typing import NamedTuple

from .scores import enrich_scores

COUNTER_LAG_S = 12


class Reading(NamedTuple):
    score: tuple[int, int]
    start: float
    end: float
    confidence: float
    inferred: bool = False


def stable_readings(reads, *, recover_early_display=False):
    for score, matching in groupby(reads, key=lambda read: read.score):
        streak = list(matching)
        for index, (first, third) in enumerate(zip(streak, streak[2:])):
            if third.start - first.start <= 3:
                if (
                    recover_early_display
                    and index >= 2
                    and streak[1].start - streak[0].start <= 1
                    and first.start - streak[0].start <= 10
                    and min(streak[0].confidence, streak[1].confidence) >= 0.9
                ):
                    index, first = 0, streak[0]
                yield Reading(
                    score, first.start, streak[-1].end, median(r.confidence for r in streak[index:])
                )
                break


def point_reads(observations, rules):
    for row in observations:
        pair = rules.score_pair(row.get("point_digits"))
        quality = row.get("point_digits_confidence", 0)
        if quality < 0.85 or not rules.valid_score(pair):
            pair = rules.score_pair(row.get("score"))
            quality = row.get("ocr_confidence", 0)
        if quality >= 0.5 and rules.valid_score(pair):
            yield Reading(pair, row["t_s"], row["t_s"], quality)


def game_reads(observations, rules):
    for row in observations:
        pair = rules.score_pair(row.get("game_wins"))
        quality = row.get("game_wins_confidence", 0)
        minimum = 0.60 if row.get("counter_color") == "red" else 0.75
        if pair is not None and max(pair) <= 4 and quality >= minimum:
            yield Reading(pair, row["t_s"], row["t_s"], quality)


def forward(before, after):
    a, b = (y - x for x, y in zip(before, after, strict=True))
    return a >= 0 and b >= 0 and 1 <= a + b <= 4


def restart_after(time, points):
    early = [p for p in points if time < p.start <= time + 120]
    for first, second in pairwise(early):
        if sum(first.score) <= 4 and forward(first.score, second.score):
            return first.start
    return None


def recover_previous_counter(wins, points, raw, rules):
    if not wins or not sum(wins[0].score):
        return wins
    first = wins[0]
    for row in reversed(raw):
        if not first.start - COUNTER_LAG_S <= row.start <= first.start + 2:
            continue
        if row.confidence < 0.9 or not rules.is_terminal(row.score):
            continue
        prior = next((p for p in reversed(points) if p.start < row.start), None)
        winner = int(row.score[1] > row.score[0])
        if prior is None or not rules.legal_step(prior.score, row.score) or not first.score[winner]:
            continue
        previous = (first.score[0] - (winner == 0), first.score[1] - (winner == 1))
        return [Reading(previous, prior.start, prior.end, row.confidence, inferred=True), *wins]
    return wins


def game_transition_windows(points, wins, raw, rules):
    if not wins:
        return []
    previous = wins[0]
    windows = []
    for current in wins[1:]:
        if current.score == previous.score:
            previous = current
        elif sum(current.score) == sum(previous.score) + 1 and forward(previous.score, current.score):
            restart = restart_after(current.start, points)
            if restart is not None:
                winner = int(current.score[1] > previous.score[1])
                # The counter may become readable several seconds after the
                # terminal points, by which time the next serve can be in play.
                terminal = next(
                    (
                        row.start
                        for row in reversed(raw)
                        if max(previous.start, current.start - COUNTER_LAG_S) <= row.start <= current.start
                        and row.confidence >= 0.9
                        and rules.is_terminal(row.score)
                        and row.score[winner] > row.score[1 - winner]
                    ),
                    current.start,
                )
                windows.append((terminal, restart))
            previous = current
    return windows


def choose_cut(window, tad):
    low, high = window
    middle = (low + high) / 2
    blocks = sorted(
        (max(low, r["start_s"]), min(high, r["end_s"]))
        for r in tad
        if r["score"] >= 0.075 and r["start_s"] < high and r["end_s"] > low
    )
    gaps = []
    cursor = low
    for start, end in [*blocks, (high, high)]:
        if start > cursor:
            gaps.append((cursor, start))
        cursor = max(cursor, end)
    for start, end in gaps:
        # Point digits may first reappear after the *next* rally has finished.
        # Prefer the first usable gap after the previous game's winning update.
        if end - start >= 0.5:
            return min(start + 1, (start + end) / 2)
    return middle


def game_score_sequence(points, raw, wins, rules, start, end):
    chain = []
    for state in points:
        if not start <= state.start < end:
            continue
        if chain and state.score == chain[-1].score:
            chain[-1] = chain[-1]._replace(end=state.end)
        elif not chain or (not rules.is_terminal(chain[-1].score) and forward(chain[-1].score, state.score)):
            chain.append(state)
    if not chain or rules.is_terminal(chain[-1].score):
        return chain
    prior = chain[-1]
    for old, new in pairwise(wins):
        if not prior.start < new.start <= end + COUNTER_LAG_S:
            continue
        if sum(new.score) != sum(old.score) + 1 or not forward(old.score, new.score):
            continue
        winner = int(new.score[1] > old.score[1])
        terminal = (prior.score[0] + (winner == 0), prior.score[1] + (winner == 1))
        if not rules.legal_step(prior.score, terminal) or not rules.is_terminal(terminal):
            continue
        # The games-won increment can prove the winner when the point digits
        # disappear or are unreadable immediately after game point.
        observed = next(
            (
                r
                for r in raw
                if prior.end < r.start < end
                and -COUNTER_LAG_S <= r.start - new.start <= 2
                and r.score == terminal
                and r.confidence >= 0.9
            ),
            None,
        )
        if observed is not None:
            return [*chain, observed]
        if new.start < end and abs(new.start - prior.end) <= 4:
            return [*chain, Reading(terminal, new.start, new.start, new.confidence, inferred=True)]
    return chain


def point_proposals(chain, rules, start, lookback, *, confirmed_game):
    if chain and sum(chain[0].score) == 1 and (confirmed_game or 3 <= chain[0].start - start <= 20):
        chain = [chain[0]._replace(score=(0, 0)), *chain]
    earliest = start
    for before, after in pairwise(chain):
        if not rules.legal_step(before.score, after.score):
            continue
        synthetic = before.start == after.start
        end = after.start - (2.0 if synthetic else 0.75)
        if end <= earliest:
            continue
        yield {
            "start_s": max(earliest, end - lookback) - start,
            "end_s": end - start,
            "score": after.confidence,
            "score_change_s": after.start - start,
            "pre_score": before.score[::-1],
            "post_score": after.score[::-1],
            "pre_score_kuai_nina": f"{before.score[1]}:{before.score[0]}",
            "first_appearance": synthetic,
        }
        earliest = end + 0.001


def grouped_candidates(tad, cuts):
    groups = [[] for _ in range(len(cuts) + 1)]
    for row in tad:
        groups[bisect_right(cuts, (row["start_s"] + row["end_s"]) / 2)].append(row)
    return groups


def fuse_by_game(module, tad, observations, duration, lookback, options):
    rules = module.score_module()
    raw = list(point_reads(observations, rules))
    points = list(stable_readings(raw, recover_early_display=True))
    wins = list(stable_readings(game_reads(observations, rules)))
    wins = recover_previous_counter(wins, points, raw, rules)
    windows = game_transition_windows(points, wins, raw, rules)
    cuts = [choose_cut(window, tad) for window in windows]
    if not cuts or cuts != sorted(set(cuts)) or not 0 < cuts[0] <= cuts[-1] < duration:
        return None
    rallies, games, warnings = [], [], []
    for index, ((start, end), candidates) in enumerate(
        zip(pairwise([0.0, *cuts, duration]), grouped_candidates(tad, cuts), strict=True), 1
    ):
        chain = game_score_sequence(points, raw, wins, rules, start, end)
        ocr = list(point_proposals(chain, rules, start, lookback, confirmed_game=index > 1))
        local_tad = [
            row | {"start_s": max(start, row["start_s"]) - start, "end_s": min(end, row["end_s"]) - start}
            for row in candidates
        ]
        terminal = chain[-1].score if chain and rules.is_terminal(chain[-1].score) else None
        result = module.postprocess(
            local_tad,
            ocr,
            **(options | {"edge_window_s": 0}),
            video_duration_s=end - start,
            score_observations=[
                {"t_s": read.start - start, "score": list(read.score[::-1])}
                for read in raw
                if start <= read.start < end
            ],
        )
        rows = result["rallies"]
        for row, score in zip(rows, enrich_scores(rows, rows, ocr), strict=True):
            rallies.append(
                row
                | {
                    "game_index": index,
                    "start_s": start + row["start_s"],
                    "end_s": min(end, start + row["end_s"]),
                    "score_label": score["score"],
                    "score_status": score["score_status"],
                }
            )
        games.append(
            {
                "index": index,
                "start_s": start,
                "end_s": end,
                "terminal_score_top_bottom": list(terminal) if terminal else None,
                "terminal_inferred": bool(terminal and chain[-1].inferred),
                "rally_count": len(rows),
                "ocr_points": len(ocr),
            }
        )
        warnings.extend(result.get("score_constraints", {}).get("warnings", []))
    return {
        "games": games,
        "rallies": rallies,
        "score_constraints": {"warnings": list(dict.fromkeys(warnings))},
    }
