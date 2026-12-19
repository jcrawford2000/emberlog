"""
Whether to give a failed incident a location, and which.

Rules pick a candidate only if it clearly stands out. A fair sound match (is_doubtful) must
also be chosen by the model; if the model picks something else, or can't be asked, there is
no pick. This is the setup measured as 51 right, 1 wrong of 105 (the plan in
https://github.com/jcrawford2000/emberlog/pull/73).
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Callable, Literal

from emberlog_locator.candidates import Candidate, Finder, is_doubtful, rule_pick

log = logging.getLogger("emberlog_locator.decide")

Reason = Literal[
    "rules",  # a clear match; no model needed
    "rules_and_model",  # a fair match the model confirmed
    "no_unit_location",  # none of the units has a known place
    "no_candidates",  # nothing real sounds alike nearby
    "no_clear_pick",  # candidates, but none stands out
    "model_disagreed",  # a fair match the model didn't choose
    "model_unavailable",  # a fair match, but the model couldn't be asked
]

# Asks the model to choose among the candidates; None means "none of these".
Confirm = Callable[[dict, list[Candidate]], "Candidate | None"]


@dataclass
class Decision:
    pick: Candidate | None
    reason: Reason
    candidates: list[Candidate] = field(default_factory=list)
    model_choice: str | None = None  # the address the model chose, "none", or None if not asked
    seconds: float = 0.0


def decide(incident: dict, finder: Finder, confirm: Confirm) -> Decision:
    started = time.monotonic()

    def done(pick: Candidate | None, reason: Reason, found: list[Candidate], choice: str | None = None):
        return Decision(pick, reason, found, choice, round(time.monotonic() - started, 2))

    if not finder.places(incident.get("units") or []):
        return done(None, "no_unit_location", [])
    found = finder.find(incident)
    if not found:
        return done(None, "no_candidates", [])
    pick = rule_pick(found)
    if pick is None:
        return done(None, "no_clear_pick", found)
    if not is_doubtful(pick):
        return done(pick, "rules", found)
    try:
        chosen = confirm(incident, found)
    except Exception as exc:  # Ollama down, timeout, bad answer: never guess without it.
        log.warning("Model unavailable for incident %s: %s", incident.get("id"), exc)
        return done(None, "model_unavailable", found)
    choice = chosen.address if chosen else "none"
    if chosen is None or chosen.address != pick.address:
        return done(None, "model_disagreed", found, choice)
    return done(pick, "rules_and_model", found, choice)
