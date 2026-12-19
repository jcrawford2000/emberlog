"""
Finds real addresses that sound like a failed one, near the units that were sent.

Every candidate is a real place, so whatever picks from the list (a rule or a model) cannot
invent an address: the county geocoder knows it, or, when the street was heard almost exactly,
the Census has a block there with that house number (then the point is the middle of the block).
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from difflib import SequenceMatcher
from functools import lru_cache
from pathlib import Path

from emberlog_locator.geo import Geocoder, Point, distance_km, significant

NEAR_KM = 4.0  # no penalty within this distance of the unit
FAR_KM = 18.0  # never suggest anything further than this
KM_PENALTY = 0.012
MIN_SOUND = 0.55
LIST_SIZE = 10
TO_VERIFY = 30
HEARD_EXACTLY = 0.95

# When the rules accept the best candidate.
GOOD_SOUND = 0.8
FAIR_SOUND = 0.6  # only close to the units: 9 in 10 dispatches are within 6 km of the station
FAIR_SOUND_KM = 8.0
LEAD = 0.08  # over the next candidate
SAME_SPOT_KM = 0.2

# Units that stay near their own station; ambulances and command units roam, so for
# those the area learned from past incidents comes first.
STATION_UNITS = re.compile(r"^(Engine|Ladder|Ladder Tender|Brush|Tanker|Rescue|Hazmat|Attack) (\d+)$")

TYPES = {
    "street": "St", "st": "St", "avenue": "Ave", "ave": "Ave", "road": "Rd", "rd": "Rd",
    "drive": "Dr", "dr": "Dr", "boulevard": "Blvd", "blvd": "Blvd", "lane": "Ln", "ln": "Ln",
    "way": "Way", "place": "Pl", "pl": "Pl", "court": "Ct", "ct": "Ct", "circle": "Cir",
    "cir": "Cir", "parkway": "Pkwy", "pkwy": "Pkwy", "terrace": "Ter", "trail": "Trl",
    "trl": "Trl", "loop": "Loop", "highway": "Hwy", "hwy": "Hwy",
}  # fmt: skip
ORDINALS = {
    "first": "1st", "second": "2nd", "third": "3rd", "fourth": "4th", "fifth": "5th", "sixth": "6th",
    "seventh": "7th", "eighth": "8th", "ninth": "9th", "tenth": "10th", "eleventh": "11th", "twelfth": "12th",
}  # fmt: skip
FREEWAYS = [
    (re.compile(r"\b(i[- ]?10|interstate 10)\b", re.I), "I-10"),
    (re.compile(r"\b(i[- ]?17|interstate 17)\b", re.I), "I-17"),
    (re.compile(r"\b(us[- ]?60)\b", re.I), "US-60"),
    (re.compile(r"\b(sr[- ]?51|state route 51)\b", re.I), "SR-51"),
    (re.compile(r"\b((a|l|loop|sr)?[- ]?101)\b", re.I), "Loop 101"),
    (re.compile(r"\b((a|l|loop|sr)?[- ]?202)\b", re.I), "Loop 202"),
    (re.compile(r"\b((a|l|loop|sr)?[- ]?303)\b", re.I), "Loop 303"),
]


@dataclass(frozen=True)
class Candidate:
    address: str
    lat: float
    lon: float
    km: float  # from the nearest dispatched unit
    sound: float  # 1.0 = sounds the same
    score: float
    approximate: bool = False  # middle of the block, not the house


@dataclass(frozen=True)
class Heard:
    """What the transcript says, split up. `numbers` holds every reading of the house number."""

    numbers: tuple[int, ...]
    direction: str
    name: str
    kind: str


@lru_cache(maxsize=None)
def phonetic(name: str) -> str:
    text = re.sub(r"[^a-z0-9]", "", name.lower())
    for old, new in (
        ("ph", "f"), ("ck", "k"), ("qu", "kw"), ("x", "ks"), ("z", "s"), ("wh", "w"), ("kn", "n"), ("wr", "r"),
        ("gh", ""), ("c", "k"), ("y", "i"), ("v", "b"), ("p", "b"), ("d", "t"), ("j", "g"),
    ):  # fmt: skip
        text = text.replace(old, new)
    return re.sub(r"(.)\1+", r"\1", text)


@lru_cache(maxsize=None)
def skeleton(text: str) -> str:
    return text[:1] + re.sub(r"[aeiou]", "", text[1:])


def sound_alike(a: str, b: str) -> float:
    """0..1. Numbered streets only match the same number: 3rd is not a misheard 43rd."""
    digits_a, digits_b = re.findall(r"\d+", a), re.findall(r"\d+", b)
    if digits_a or digits_b:
        return 1.0 if digits_a == digits_b else 0.0
    a, b = phonetic(a), phonetic(b)
    if not a or not b:
        return 0.0
    whole = SequenceMatcher(None, a, b, autojunk=False).ratio()
    consonants = SequenceMatcher(None, skeleton(a), skeleton(b), autojunk=False).ratio()
    return 0.6 * whole + 0.4 * consonants


def read_numbers(text: str) -> tuple[int, ...]:
    """ "40/20" is 4020 said as "forty twenty"; keep the last part too, in case it isn't."""
    parts = re.findall(r"\d+", text)
    readings = ["".join(parts), parts[-1]] if len(parts) > 1 else parts
    return tuple(dict.fromkeys(int(r) for r in readings if len(r) <= 5))


def read_street(text: str) -> tuple[str, str, str]:
    """ "West Las Prisas Lane" -> ("W", "Las Prisas", "Ln")."""
    words = [ORDINALS.get(w.lower(), w) for w in re.sub(r"[^\w\s']", " ", text).split()]
    direction = ""
    if words and words[0].lower() in {"north", "south", "east", "west", "n", "s", "e", "w"}:
        direction = words.pop(0)[0].upper()
    kind = ""
    for index, word in enumerate(words):
        if index and word.lower() in TYPES:
            kind = TYPES[word.lower()]
            words = words[:index]
            break
    return direction, " ".join(words[:5]), kind


HOUSE = re.compile(r"^(\d[\d/:\-.]*) +(.+)")


def read_house(address: str, transcript: str) -> Heard | None:
    """
    The address as stored, plus the start of a split house number if the parser lost it:
    "40/20 East Creosote Drive" is stored as "20 E Creosote Dr".
    """
    match = HOUSE.match(address)
    if not match:
        return None
    direction, name, kind = read_street(match[2])
    if not name or name.lower() in TYPES:
        return None
    number = match[1]
    first_word = re.escape(name.split()[0])
    said = re.search(
        rf"\b(\d{{1,3}}[/:\-.]{re.escape(number)})[ -]+(?:(?:North|South|East|West|N|S|E|W)\b[ -]*)?{first_word}",
        transcript,
        re.I,
    )
    return Heard(read_numbers(said[1] if said else number), direction, name, kind)


def read_crossing(address: str) -> tuple[str, str] | None:
    parts = re.split(r"\s+(?:and|at|or|in|&)\s+", address, maxsplit=1, flags=re.I)
    return (parts[0], parts[1]) if len(parts) == 2 else None


def freeway(text: str) -> str | None:
    return next((name for pattern, name in FREEWAYS if pattern.search(text)), None)


class Finder:
    def __init__(self, streets: Path, stations: Path, unit_areas: Path, geocoder: Geocoder):
        self.streets = json.loads(streets.read_text())
        self.stations = {k: tuple(v) for k, v in json.loads(stations.read_text()).items()}
        self.areas = json.loads(unit_areas.read_text())
        self.parts = {street: read_street(street) for street in self.streets}
        self.geocoder = geocoder

    def unit_place(self, unit: str, use_stations: bool = True) -> Point | None:
        learned = tuple(self.areas[unit][:2]) if unit in self.areas else None
        match = STATION_UNITS.match(unit)
        station = None
        if use_stations and match:
            number = match[2]
            # Second companies add a digit (Engine 2840 is Station 284) or 900 (Rescue 918 is 18).
            for guess in (number, number[:-1] if len(number) == 4 else "", str(int(number) - 900)):
                if guess in self.stations:
                    station = self.stations[guess]
                    break
        return station or learned

    def places(self, units: list[str], use_stations: bool = True) -> list[Point]:
        return [p for p in (self.unit_place(u, use_stations) for u in units) if p]

    def _rank(self, sound: float, km: float, bonus: float = 0.0) -> float:
        return round(sound + bonus - KM_PENALTY * max(0.0, km - NEAR_KM), 3)

    def _streets_like(self, name: str, direction: str, kind: str, places: list[Point]):
        """(sound, street, its ranges near the units), best-sounding first."""
        found = []
        for street, ranges in self.streets.items():
            other_direction, other_name, other_kind = self.parts[street]
            sound = sound_alike(name, other_name)
            if sound < MIN_SOUND:
                continue
            if direction and other_direction != direction:
                sound -= 0.06
            if kind and other_kind != kind:
                # 12th Ave and 12th St are on opposite sides of Phoenix.
                sound -= 0.2 if re.search(r"\d", name) else 0.04
            near = [r for r in ranges if min(distance_km(p, (r[2], r[3])) for p in places) <= FAR_KM]
            if near:
                found.append((sound, street, near))
        return sorted(found, key=lambda item: -item[0])

    def houses(self, heard: Heard, places: list[Point]) -> list[Candidate]:
        guesses = []
        for sound, street, ranges in self._streets_like(heard.name, heard.direction, heard.kind, places):
            for order, number in enumerate(heard.numbers):
                # The same address can exist in two cities: of the blocks that fit, take the
                # one nearest the units.
                low, high, lat, lon, zip_code = min(
                    ranges,
                    key=lambda r: (
                        max(r[0] - number, number - r[1], 0),
                        min(distance_km(p, (r[2], r[3])) for p in places),
                    ),
                )
                gap = max(low - number, number - high, 0)
                if gap > 1500:
                    continue
                km = min(distance_km(p, (lat, lon)) for p in places)
                bonus = (0.06 if gap == 0 else 0.0) - 0.03 * order
                has_block = gap == 0 and sound >= HEARD_EXACTLY
                rank = self._rank(sound, km, bonus)
                guesses.append((rank, sound, f"{number} {street}", zip_code, (lat, lon), has_block))
        guesses.sort(reverse=True)
        found: dict[str, Candidate] = {}
        for _, sound, address, zip_code, street_point, has_block in guesses[:TO_VERIFY]:
            point = self.geocoder.house(address, zip_code, street_point)
            approximate = point is None and has_block
            if approximate:
                point = street_point
            if point is None or address in found:
                continue
            km = min(distance_km(p, point) for p in places)
            if km <= FAR_KM:
                score = self._rank(sound, km, 0.06)
                found[address] = Candidate(address, *point, round(km, 1), round(sound, 2), score, approximate)
        return sorted(found.values(), key=lambda c: -c.score)[:LIST_SIZE]

    def crossings(self, pair: tuple[str, str], places: list[Point]) -> list[Candidate]:
        sides = []
        for text in pair:
            road = freeway(text)
            if road:
                sides.append([(1.0, road)])
                continue
            direction, name, kind = read_street(text)
            best: dict[str, tuple[float, str]] = {}
            for sound, street, _ in self._streets_like(name, "", kind, places):
                plain = " ".join(filter(None, self.parts[street][1:]))
                best.setdefault(plain, (sound, plain))
            sides.append(list(best.values())[:12])
        # A named freeway is certain, so it says nothing about how well the street was heard:
        # such a crossing sounds only as alike as its street does.
        exact = [freeway(text) is not None for text in pair]
        def heard(a: tuple[float, str], b: tuple[float, str]) -> float:
            if exact[0] != exact[1]:
                return b[0] if exact[0] else a[0]
            return (a[0] + b[0]) / 2

        pairs = sorted((heard(a, b), a[1], b[1]) for a in sides[0] for b in sides[1])[::-1]
        found: dict[str, Candidate] = {}
        for sound, first, second in pairs[:TO_VERIFY]:
            points = self.geocoder.crossing(first, second)
            if not points or significant(first) == significant(second):
                continue
            point = min(points, key=lambda q: min(distance_km(p, q) for p in places))
            km = min(distance_km(p, point) for p in places)
            if km <= FAR_KM:
                address = f"{first} and {second}"
                found[address] = Candidate(address, *point, round(km, 1), round(sound, 2), self._rank(sound, km))
        return sorted(found.values(), key=lambda c: -c.score)[:LIST_SIZE]

    def find(self, incident: dict, use_stations: bool = True) -> list[Candidate]:
        places = self.places(incident["units"], use_stations)
        if not places:
            return []
        pair = read_crossing(incident["address"])
        heard = read_house(incident["address"], incident["transcript"])
        if pair and not heard:
            return self.crossings(pair, places)
        return self.houses(heard, places) if heard else []


def rule_pick(candidates: list[Candidate]) -> Candidate | None:
    """
    The best candidate, if it stands out. Thresholds were chosen on 150 dispatches confirmed
    by ear in December 2026 (the plan in https://github.com/jcrawford2000/emberlog/pull/73).
    """
    if not candidates:
        return None
    best = candidates[0]
    # "47th Ln" and "47th Dr" side by side are one answer as far as the map is concerned.
    rivals = [c for c in candidates[1:] if distance_km((c.lat, c.lon), (best.lat, best.lon)) > SAME_SPOT_KM]
    clear = not rivals or best.score - rivals[0].score >= LEAD
    if best.sound == 1.0 and all(c.sound < 1.0 for c in rivals):
        return best  # exactly what was said; the geocoder only needed the right city
    if best.sound >= GOOD_SOUND and clear:
        return best
    if best.sound >= FAIR_SOUND and clear and best.km <= FAIR_SOUND_KM:
        return best
    return None


def is_doubtful(pick: Candidate) -> bool:
    """A fair match, which a model should confirm before it is used."""
    return pick.sound < GOOD_SOUND


def as_dicts(candidates: list[Candidate]) -> list[dict]:
    return [asdict(c) for c in candidates]
