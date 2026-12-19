"""Which earlier incident a new dispatch adds to (roadmap Phase 5, decision D4).

A dispatch links to the most recent incident at the same address within the
matching window, using the channel as a tiebreaker. It links to that incident's
parent when it has one, so every link points at the first dispatch and links
never nest. When nothing matches it stays unlinked.
"""

import re
from dataclasses import dataclass
from datetime import datetime

_WORDS = {
    "north": "n", "south": "s", "east": "e", "west": "w",
    "street": "st", "avenue": "ave", "road": "rd", "drive": "dr",
    "boulevard": "blvd", "lane": "ln", "place": "pl", "court": "ct",
    "circle": "cir", "parkway": "pkwy", "trail": "trl", "highway": "hwy",
    "and": "&", "at": "&",
}
_NOT_WORD = re.compile(r"[^a-z0-9& ]+")


def address_key(address: str | None) -> str:
    """Normalize an address so spellings of one place compare equal.

    "1110 North Dysart Road" and "1110 N Dysart Rd" give the same key, and so do
    "27th Ave and Indian School" and "Indian School & 27th Avenue". Empty when
    there is no address.
    """
    if not address:
        return ""
    words = [_WORDS.get(w, w) for w in _NOT_WORD.sub(" ", address.lower()).split()]
    # An intersection is the same place whichever street is named first.
    streets = (" ".join(street.split()) for street in " ".join(words).split("&"))
    return " & ".join(sorted(street for street in streets if street))


@dataclass(frozen=True)
class LinkCandidate:
    """An earlier incident inside the matching window."""

    id: int
    dispatched_at: datetime
    address: str | None
    channel: str | None
    parent_incident_id: int | None


def choose_parent(
    candidates: list[LinkCandidate], *, address: str | None, channel: str | None
) -> int | None:
    """The id a new dispatch at `address` on `channel` links to, or None."""
    key = address_key(address)
    if not key:
        return None
    matches = [c for c in candidates if address_key(c.address) == key]
    if not matches:
        return None
    newest = max(c.dispatched_at for c in matches)
    tied = [c for c in matches if c.dispatched_at == newest]
    pick = max(tied, key=lambda c: (c.channel == channel, c.id))
    return pick.parent_incident_id or pick.id
