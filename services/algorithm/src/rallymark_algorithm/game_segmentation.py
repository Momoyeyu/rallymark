"""Partition one video's existing predictions using stable scoreboard resets."""

from bisect import bisect_right
from itertools import groupby, pairwise
from statistics import median

from .scores import enrich_scores


def stable_runs(observations, rules):
    reads = (
        (rules.score_pair(row.get("score")), row["t_s"], row.get("ocr_confidence", 0)) for row in observations
    )
    # The same digit can consistently score lower confidence in the opening graphic.
    # Require repeated reads and a rising score sequence before confirming a reset.
    valid = (read for read in reads if rules.valid_score(read[0]) and read[2] >= 0.5)
    for score, matching in groupby(valid, key=lambda read: read[0]):
        streak = list(matching)
        first = next(
            (index for index in range(len(streak) - 2) if streak[index + 2][1] - streak[index][1] <= 3),
            None,
        )
        if first is not None:
            yield score, streak[first][1], streak[-1][1], median(read[2] for read in streak[first:])


def advances(rules, before, after):
    delta = after[0] - before[0], after[1] - before[1]
    return not rules.is_terminal(before) and min(delta) >= 0 and 0 < sum(delta) <= 4


def confirmed_restart(rules, previous, following):
    seed, first, _, _ = following[0]
    terminal = rules.is_terminal(previous[0])
    if sum(seed) > 2 or max(previous[0]) < 8 or first <= previous[2]:
        return False
    if not terminal and first - previous[2] < 6:
        return False
    needed = 1 if terminal else 2
    for score, time, _, _ in following[1:7]:
        if time - first > 90 or sum(score) >= sum(previous[0]):
            break
        if advances(rules, seed, score):
            seed = score
            needed -= 1
            if not needed:
                return True
    return False


def split_states(observations, rules):
    runs = list(stable_runs(observations, rules))
    if not runs:
        return []
    games = [[runs[0]]]
    for index, state in enumerate(runs[1:], 1):
        previous = games[-1][-1]
        if previous[0] == state[0]:
            games[-1][-1] = (previous[0], previous[1], state[2], previous[3])
        elif advances(rules, previous[0], state[0]):
            games[-1].append(state)
        elif confirmed_restart(rules, previous, runs[index : index + 7]):
            games.append([state])
    return games


def bounded(rows, start, end):
    for row in rows:
        left, right = max(start, row["start_s"]), min(end, row["end_s"])
        if right > left:
            yield row | {"start_s": left - start, "end_s": right - start}


def rally_proposals(states, rules, start, lookback, *, confirmed_start):
    initial = states[0]
    if confirmed_start and sum(initial[0]) == 1:
        states = [((0, 0), *initial[1:]), *states]
    earliest = start
    for before, after in pairwise(states):
        if not rules.legal_step(before[0], after[0]):
            continue
        first_appearance = before[1] == after[1]
        end = after[1] - (2.0 if first_appearance else 0.75)
        if end > earliest:
            yield {
                "start_s": max(earliest, end - lookback),
                "end_s": end,
                "score": after[3],
                "score_change_s": after[1] - start,
                "pre_score": before[0][::-1],
                "post_score": after[0][::-1],
                "pre_score_kuai_nina": f"{before[0][1]}:{before[0][0]}",
                "first_appearance": first_appearance,
            }
            # The fusion code also merges intervals which touch at their endpoints.
            earliest = end + 0.001


def trailing_score_evidence(rules, observations, previous, limit):
    if rules.is_terminal(previous[0]):
        return previous[2], None
    tail = [row for row in observations if previous[2] < row["t_s"] < limit]
    last_seen = previous[2]
    terminal = None
    for index, row in enumerate(tail):
        pair = rules.score_pair(row.get("score"))
        if pair is None or row.get("ocr_confidence", 0) < 0.8:
            continue
        if max(pair) < max(previous[0]) - 1 or sum(pair) < sum(previous[0]) - 4:
            continue
        time = row["t_s"]
        last_seen = time
        next_samples = [sample for sample in tail[index + 1 : index + 11] if sample["t_s"] <= time + 5]
        if (
            row["ocr_confidence"] >= 0.95
            and rules.legal_step(previous[0], pair)
            and rules.is_terminal(pair)
            and sum(sample.get("score") is None for sample in next_samples) >= 4
            and all(sample.get("score") in (None, list(pair)) for sample in next_samples)
        ):
            terminal = (pair, time, time, row["ocr_confidence"])
    return last_seen, terminal


def boundary_time(left, right, tad):
    midpoint = (left + right) / 2
    candidates = sorted(
        (max(left, row["start_s"]), min(right, row["end_s"]))
        for row in tad
        if row["score"] >= 0.35 and row["start_s"] < right and row["end_s"] > left
    )
    gaps = []
    cursor = left
    for start, end in candidates + [(right, right)]:
        if start > cursor:
            gaps.append((cursor, start))
        cursor = max(cursor, end)
    if not gaps:
        return midpoint
    start, end = max(gaps, key=lambda gap: (gap[1] - gap[0], -abs(sum(gap) / 2 - midpoint)))
    return (start + end) / 2


def fuse_games(module, tad, observations, duration, lookback, options):
    rules = module.score_module()
    states = split_states(observations, rules)
    if len(states) < 2:
        return None
    starts = [game[0][1] for game in states[1:]]
    ends = []
    for game, next_start in zip(states, [*starts, duration], strict=True):
        last_seen, terminal = trailing_score_evidence(rules, observations, game[-1], next_start)
        ends.append(last_seen)
        if terminal:
            game.append(terminal)
    cuts = [boundary_time(left, right, tad) for left, right in zip(ends[:-1], starts, strict=True)]
    if sorted(set(cuts)) != cuts or any(not 0 < cut < duration for cut in cuts):
        return None
    grouped = [[] for _ in states]
    for row in tad:
        index = bisect_right(cuts, (row["start_s"] + row["end_s"]) / 2)
        grouped[index].append(row)
    games, rallies, warnings = [], [], []
    for index, (scores, candidates, (start, end)) in enumerate(
        zip(states, grouped, pairwise([0, *cuts, duration]), strict=True), 1
    ):
        terminal = scores[-1][0] if rules.is_terminal(scores[-1][0]) else None
        starts_at_zero = scores[0][0] == (0, 0)
        proposals = rally_proposals(scores, rules, start, lookback, confirmed_start=index > 1)
        ocr = list(bounded(proposals, start, end))
        local = module.postprocess(
            list(bounded(candidates, start, end)),
            ocr,
            **(
                options
                | {
                    "edge_window_s": options["edge_window_s"] if starts_at_zero and terminal else 0,
                    "video_duration_s": end - start,
                    "score_observations": [
                        row | {"t_s": row["t_s"] - start} for row in observations if start <= row["t_s"] < end
                    ],
                }
            ),
        )
        rows = local["rallies"]
        for row, labeled in zip(rows, enrich_scores(rows, rows, ocr), strict=True):
            rallies.append(
                row
                | {
                    "game_index": index,
                    "score_label": labeled["score"],
                    "score_status": labeled["score_status"],
                    "start_s": start + row["start_s"],
                    "end_s": min(end, start + row["end_s"]),
                }
            )
        games.append(
            {
                "index": index,
                "start_s": start,
                "end_s": end,
                "starts_at_zero": starts_at_zero,
                "terminal_score_top_bottom": list(terminal) if terminal else None,
                "ocr_states": len(scores),
                "rally_count": len(local["rallies"]),
                "score_constraints": local.get("score_constraints", {}),
            }
        )
        warnings.extend(local.get("score_constraints", {}).get("warnings", []))
    return {
        "games": games,
        "rallies": rallies,
        "score_constraints": {"warnings": list(dict.fromkeys(warnings))},
    }
