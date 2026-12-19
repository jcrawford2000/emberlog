"""Run from packages/modules/locator: python -m unittest discover -s tests -t ."""

import unittest

from emberlog_locator.candidates import Candidate, Finder, read_house, read_street, rule_pick, sound_alike
from emberlog_locator.geo import Geocoder


def candidate(address: str, sound: float, score: float, km: float = 1.0, lat: float | None = None) -> Candidate:
    """Each address gets its own spot unless lat is given."""
    return Candidate(address, lat or 33.0 + ord(address[0]) / 100, -112.0, km, sound, score)


class ReadHouse(unittest.TestCase):
    def test_rejoins_a_split_number_and_keeps_the_stored_one(self):
        heard = read_house("20 E Creosote Dr", "Engine 49, K-Deck 3, 40/20 East Creosote Drive.")
        self.assertEqual(heard.numbers, (4020, 20))
        self.assertEqual((heard.direction, heard.name, heard.kind), ("E", "Creosote", "Dr"))

    def test_does_not_join_the_channel_number(self):
        heard = read_house("8206 W Planet Ln", "Ladder 195 K-Deck 8 8206 West Planet Lane")
        self.assertEqual(heard.numbers, (8206,))

    def test_a_street_without_a_name_is_not_an_address(self):
        self.assertIsNone(read_house("4000 N Avenue", "Ladder 9, 4000 North Avenue."))

    def test_ignores_unit_numbers(self):
        self.assertIsNone(read_house("Pahagum Drive and University Drive", "Ladder Tender 276, west 7th"))


class Streets(unittest.TestCase):
    def test_parts(self):
        self.assertEqual(read_street("West Las Prisas Lane"), ("W", "Las Prisas", "Ln"))
        self.assertEqual(read_street("First Avenue"), ("", "1st", "Ave"))

    def test_sounds(self):
        self.assertGreater(sound_alike("Isart", "Dysart"), sound_alike("Isart", "Estrella"))
        self.assertEqual(sound_alike("3rd", "43rd"), 0.0)


class FakeCounty:
    """A geocoder that knows the given addresses, each as {lookup text: hits}."""

    def __init__(self, known: dict):
        self.known = known

    candidates = lambda self, text: self.known.get(text, [])
    house = Geocoder.house
    crossing = Geocoder.crossing


class Houses(unittest.TestCase):
    INCIDENT = {"address": "100 W Merced St", "transcript": "", "units": ["Engine 1"]}

    def find(self, known: dict, address: str = "100 W Merced St"):
        finder = Finder.__new__(Finder)
        finder.streets = {"W Merced St": [[100, 198, 33.05, -111.94, "85138"]]}
        finder.parts = {"W Merced St": ("W", "Merced", "St")}
        finder.stations, finder.areas = {"1": (33.05, -111.95)}, {}
        finder.geocoder = FakeCounty(known)
        return finder.find({**self.INCIDENT, "address": address})

    def hit(self, lat: float):
        return {"address": "100 W MERCED ST, MARICOPA, AZ, 85239", "type": "PointAddress", "point": [lat, -111.94]}

    def test_an_old_zip_does_not_hide_the_house(self):
        (found,) = self.find({"100 W Merced St": [self.hit(33.0501)]})
        self.assertEqual((found.lat, found.approximate), (33.0501, False))

    def test_a_namesake_elsewhere_is_not_used(self):
        (found,) = self.find({"100 W Merced St": [self.hit(33.5)]})
        self.assertTrue(found.approximate)

    def test_the_block_only_counts_when_heard_exactly(self):
        self.assertTrue(self.find({})[0].approximate)
        self.assertEqual(self.find({}, "100 W Mersey St"), [])
        self.assertEqual(self.find({}, "250 W Merced St"), [])


class SameAddressInTwoCities(unittest.TestCase):
    def test_takes_the_one_near_the_unit(self):
        finder = Finder.__new__(Finder)
        far, near = [200, 298, 33.43, -111.83, "85201"], [200, 298, 33.32, -111.83, "85225"]
        finder.streets = {"E Knox Rd": [far, near]}
        finder.parts = {"E Knox Rd": read_street("E Knox Rd")}
        finder.stations, finder.areas = {"1": (33.33, -111.83)}, {}
        finder.geocoder = FakeCounty({})
        (found,) = finder.find({"address": "200 E Knox Rd", "transcript": "", "units": ["Engine 1"]})
        self.assertEqual(found.lat, 33.32)


class NumberedStreets(unittest.TestCase):
    def test_avenue_is_not_street(self):
        finder = Finder.__new__(Finder)
        finder.streets = {s: [[9000, 9098, 33.36, -112.08, "85041"]] for s in ("S 12th St", "S 12th Ave")}
        finder.parts = {s: read_street(s) for s in finder.streets}
        found = {street: sound for sound, street, _ in finder._streets_like("12th", "S", "Ave", [(33.36, -112.08)])}
        self.assertEqual(found["S 12th Ave"], 1.0)
        self.assertLess(found["S 12th St"], 0.85)


class RulePick(unittest.TestCase):
    def test_needs_a_clear_lead(self):
        self.assertIsNone(rule_pick([candidate("a", 0.9, 0.95), candidate("b", 0.88, 0.93)]))
        self.assertEqual(rule_pick([candidate("a", 0.9, 0.95), candidate("b", 0.7, 0.7)]).address, "a")

    def test_takes_the_only_exact_match(self):
        self.assertEqual(rule_pick([candidate("a", 1.0, 1.06), candidate("b", 0.94, 1.0)]).address, "a")
        self.assertIsNone(rule_pick([candidate("a", 1.0, 1.06), candidate("b", 1.0, 1.05)]))

    def test_a_fair_match_must_be_close(self):
        self.assertIsNotNone(rule_pick([candidate("a", 0.65, 0.7, km=3)]))
        self.assertIsNone(rule_pick([candidate("a", 0.65, 0.7, km=12)]))

    def test_neighbours_are_not_rivals(self):
        pair = [candidate("a", 0.9, 0.95, lat=33.5), candidate("b", 0.9, 0.94, lat=33.5005)]
        self.assertEqual(rule_pick(pair).address, "a")


if __name__ == "__main__":
    unittest.main()


class FreewayCrossings(unittest.TestCase):
    def find(self, address: str):
        finder = Finder.__new__(Finder)
        finder.streets = {"W Pinnacle Vista Trl": [[2000, 2098, 33.733, -112.122, "85085"]]}
        finder.parts = {"W Pinnacle Vista Trl": read_street("W Pinnacle Vista Trl")}
        finder.stations, finder.areas = {"1": (33.72, -112.12)}, {}
        hit = {"address": "I-17 & W PINNACLE VISTA TRL, PHOENIX, AZ", "type": "StreetInt", "point": [33.733, -112.122]}
        finder.geocoder = FakeCounty({"I-17 and Pinnacle Vista Trl": [hit]})
        return finder.find({"address": address, "transcript": "", "units": ["Engine 1"]})

    def test_the_freeway_does_not_make_a_weak_street_sound_good(self):
        # "I-17 at milepost 246" was placed at Pinnacle Vista by the rules alone.
        (found,) = self.find("I-17 and milepost")
        self.assertLess(found.sound, 0.8)
        self.assertEqual(found.sound, round(sound_alike("milepost", "Pinnacle Vista"), 2))

    def test_a_street_heard_exactly_still_sounds_the_same(self):
        (found,) = self.find("I-17 and Pinnacle Vista Trail")
        self.assertEqual((found.address, found.sound), ("I-17 and Pinnacle Vista Trl", 1.0))
