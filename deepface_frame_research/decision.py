"""Pure decision logic. A missing observation always breaks a streak."""
from dataclasses import dataclass

UNKNOWN = "UNKNOWN"
RULES = (1, 3, 5)


@dataclass(frozen=True)
class Observation:
    frame_index: int
    video_s: float
    elapsed_s: float
    label: str | None


def first_decisions(observations, rules=RULES):
    decisions = {n: None for n in rules}
    previous = None
    streak = 0
    last_index = None
    for obs in observations:
        if last_index is not None and obs.frame_index != last_index + 1:
            previous, streak = None, 0
        last_index = obs.frame_index
        if obs.label is None:
            previous, streak = None, 0
            continue
        streak = streak + 1 if obs.label == previous else 1
        previous = obs.label
        for n in rules:
            if decisions[n] is None and streak >= n:
                decisions[n] = obs
    return decisions


def outcome(expected, decision):
    if decision is None:
        return "no_decision"
    return "correct" if decision.label == expected else "wrong"
