"""Resolve non-monotone scoreboard reads on frozen game windows, without labels."""

import sys
from itertools import pairwise
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ALGORITHM = ROOT / "services/algorithm"
sys.path.insert(0, str(ALGORITHM / "src"))
sys.path.insert(0, str(ALGORITHM / "vendor/ftt/code"))
import ftt_score_rules as rules
from rallymark_algorithm import scoreboard_games as games

METHODS = ("greedy", "total_only", "monotone", "consensus", "consensus_gap")


def supports_edge(left, right, method):
    if rules.is_terminal(left.score):
        return False
    if method == "total_only":
        return 1 <= sum(right.score) - sum(left.score) <= 4
    return games.forward(left.score, right.score)


def best_chain(states, method):
    """Trace a maximum support path. Ties prefer earlier predecessors."""
    if not states:
        return []
    parents = []
    values = []
    for j, current in enumerate(states):
        choice = (0, 0, 0)
        parent = None
        for i in range(j):
            prior = states[i]
            if not supports_edge(prior, current, method):
                continue
            count, legal, confidence = values[i]
            if method in ("consensus", "consensus_gap"):
                legal += int(rules.legal_step(prior.score, current.score))
            objective = (count, legal, confidence)
            if objective > choice:
                parent, choice = i, objective
        reward = (
            round(current.confidence * 10000)
            if method in ("consensus", "consensus_gap")
            else 0
        )
        values.append((choice[0] + 1, choice[1], choice[2] + reward))
        parents.append(parent)
    selected = []
    index = max(range(len(states)), key=values.__getitem__)
    while index is not None:
        selected.append(states[index])
        index = parents[index]
    return list(reversed(selected))


def markers(chain, start, game_number, recover_gaps):
    """Report the last visible update after a gap once; never create times for hidden points."""
    proposals = list(
        games.point_proposals(chain, rules, start, 5.25, confirmed_game=game_number > 1)
    )
    result = [
        (row["end_s"] + start, tuple(row["post_score"][::-1]), "step")
        for row in proposals
    ]
    if recover_gaps:
        for prior, current in pairwise(chain):
            if (
                games.forward(prior.score, current.score)
                and sum(current.score) - sum(prior.score) > 1
                and current.start - 0.75 > start
            ):
                result.append((current.start - 0.75, current.score, "jump"))
    events = []
    previous = start
    for end, pair, source in sorted(result):
        if end > previous:
            events.append(
                {
                    "game": game_number,
                    "start_s": max(previous, end - 5.25),
                    "end_s": end,
                    "post": list(pair),
                    "source": source,
                }
            )
            previous = end + 0.001
    return events


def decode(observations, duration):
    """All arms share the same point reads and score-only boundaries."""
    raw = list(games.point_reads(observations, rules))
    points = list(games.stable_readings(raw, recover_early_display=True))
    wins = list(games.stable_readings(games.game_reads(observations, rules)))
    wins = games.recover_previous_counter(wins, points, raw, rules)
    windows = games.game_transition_windows(points, wins, raw, rules)
    cuts = [games.choose_cut(window, []) for window in windows]
    if not cuts or cuts != sorted(set(cuts)) or cuts[0] <= 0 or cuts[-1] >= duration:
        cuts = []
    output = {name: [] for name in METHODS}
    for number, (start, end) in enumerate(pairwise([0, *cuts, duration]), 1):
        states = [p for p in points if start <= p.start < end]
        for method in METHODS:
            if method == "greedy":
                chain = games.game_score_sequence(states, raw, wins, rules, start, end)
            else:
                path = best_chain(states, method)
                # Keep terminal recovery identical. It accepts only coordinate-wise
                # forward steps, so the count-only control also passes this filter.
                chain = games.game_score_sequence(path, raw, wins, rules, start, end)
            output[method].extend(
                markers(chain, start, number, method == "consensus_gap")
            )
    return cuts, output
