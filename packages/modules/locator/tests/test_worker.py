"""Run from packages/modules/locator: python -m unittest discover -s tests -t ."""

import json
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path

from emberlog_locator.candidates import Candidate
from emberlog_locator.decide import decide
from emberlog_locator.settings import load
from emberlog_locator.worker import Locator, parse_sse, read_decided

CLEAR = Candidate("1110 N Dysart Rd", 33.46, -112.34, 2.0, 0.9, 0.96)
FAIR = Candidate("1110 N Dysart Rd", 33.46, -112.34, 2.0, 0.7, 0.76)
FAR_OFF = Candidate("9 W Elsewhere St", 33.70, -112.00, 9.0, 0.5, 0.40)


class FakeGeocoder:
    def __init__(self):
        self.saves = 0

    def save(self):
        self.saves += 1


class FakeFinder:
    def __init__(self, found, places=((33.45, -112.33),)):
        self.found, self._places, self.geocoder = found, list(places), FakeGeocoder()

    def places(self, units, use_stations=True):
        return self._places if units else []

    def find(self, incident, use_stations=True):
        return list(self.found)


def incident(id=1, status="not_found", address="1110 N Isart Rd", minutes_ago=1):
    created = datetime.now(UTC) - timedelta(minutes=minutes_ago)
    return {
        "id": id,
        "address": address,
        "units": ["Engine 281"],
        "transcript": "Engine 281 1110 North Isart Road",
        "geocode_status": status,
        "dispatched_at": "2026-12-18T08:00:00-07:00",
        "created_at": created.isoformat().replace("+00:00", "Z"),
    }


class Decide(unittest.TestCase):
    def never_asked(self, *_):
        raise AssertionError("the model should not be asked")

    def test_a_clear_match_needs_no_model(self):
        d = decide(incident(), FakeFinder([CLEAR]), self.never_asked)
        self.assertEqual((d.pick, d.reason, d.model_choice), (CLEAR, "rules", None))

    def test_a_fair_match_needs_the_model_to_agree(self):
        agree = decide(incident(), FakeFinder([FAIR]), lambda i, c: FAIR)
        self.assertEqual((agree.pick, agree.reason), (FAIR, "rules_and_model"))
        other = decide(incident(), FakeFinder([FAIR, FAR_OFF]), lambda i, c: FAR_OFF)
        self.assertEqual((other.pick, other.reason, other.model_choice), (None, "model_disagreed", FAR_OFF.address))
        none = decide(incident(), FakeFinder([FAIR]), lambda i, c: None)
        self.assertEqual((none.pick, none.reason, none.model_choice), (None, "model_disagreed", "none"))

    def test_no_model_means_no_fair_pick(self):
        def down(*_):
            raise OSError("connection refused")

        d = decide(incident(), FakeFinder([FAIR]), down)
        self.assertEqual((d.pick, d.reason), (None, "model_unavailable"))

    def test_nothing_to_go_on(self):
        self.assertEqual(decide(incident(), FakeFinder([CLEAR], places=()), self.never_asked).reason, "no_unit_location")
        self.assertEqual(decide(incident(), FakeFinder([]), self.never_asked).reason, "no_candidates")
        tie = [CLEAR, Candidate("1110 N Dysart Ave", 33.50, -112.34, 2.0, 0.9, 0.95)]
        self.assertEqual(decide(incident(), FakeFinder(tie), self.never_asked).reason, "no_clear_pick")


class ParseSse(unittest.TestCase):
    def test_reads_events_and_skips_comments(self):
        lines = ["event: ping\n", "data: {}\n", "\n", ": comment\n", "event: dispatch.incident.created\n",
                 'data: {"a":\n', "data: 1}\n", "\n", "data: tail-without-blank-line\n"]  # fmt: skip
        self.assertEqual(
            list(parse_sse(lines)),
            [("ping", "{}"), ("dispatch.incident.created", '{"a":\n1}')],
        )


class FakeApi:
    def __init__(self, stored=(), events=()):
        self.stored, self.events, self.sent = list(stored), list(events), []
        self.answer = 200

    def incidents_since(self, since):
        return [i for i in self.stored if datetime.fromisoformat(i["created_at"].replace("Z", "+00:00")) >= since]

    def stream(self):
        yield ("ping", "{}")
        for payload in self.events:
            yield ("dispatch.incident.created", json.dumps({"event_type": "dispatch.incident.created", "payload": payload}))

    def send_location(self, incident_id, address, lat, lon):
        self.sent.append((incident_id, address, lat, lon))
        return self.answer


class Worker(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())

    def locator(self, api, mode="trial", found=(CLEAR,)):
        settings = load(
            {"LOCATOR_API_URL": "http://api", "LOCATOR_MODE": mode, "LOCATOR_API_KEY": "k", "LOCATOR_DATA_DIR": str(self.dir)}
        )
        return Locator(settings, FakeFinder(list(found)), lambda i, c: None, api, sleep=lambda s: None)

    def decisions(self):
        path = self.dir / "decisions.jsonl"
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

    def test_trial_mode_logs_and_sends_nothing(self):
        api = FakeApi(events=[incident(1)])
        self.locator(api).listen_once()
        self.assertEqual(api.sent, [])
        (record,) = self.decisions()
        self.assertEqual((record["incident_id"], record["reason"], record["mode"]), (1, "rules", "trial"))
        self.assertEqual(record["pick"]["address"], CLEAR.address)
        self.assertIsNone(record["sent"])

    def test_live_mode_sends_the_pick(self):
        api = FakeApi(events=[incident(1)])
        self.locator(api, mode="live").listen_once()
        self.assertEqual(api.sent, [(1, CLEAR.address, CLEAR.lat, CLEAR.lon)])
        self.assertEqual(self.decisions()[0]["sent"], 200)

    def test_live_mode_sends_nothing_without_a_pick(self):
        api = FakeApi(events=[incident(1)])
        self.locator(api, mode="live", found=()).listen_once()
        self.assertEqual(api.sent, [])
        self.assertEqual(self.decisions()[0]["reason"], "no_candidates")

    def test_only_failed_lookups_with_an_address(self):
        api = FakeApi(events=[incident(1, "ok"), incident(2, "error"), incident(3, None), incident(4, address=None), incident(5)])
        self.locator(api).listen_once()
        self.assertEqual([r["incident_id"] for r in self.decisions()], [5])

    def test_sweep_catches_up_and_a_restart_never_decides_twice(self):
        stored = [incident(1), incident(2, minutes_ago=200), incident(3, "ok")]
        api = FakeApi(stored=stored, events=[incident(1), incident(4)])
        self.locator(api).listen_once()
        self.assertEqual([r["incident_id"] for r in self.decisions()], [1, 4])
        # Restart: the same incidents again.
        self.locator(FakeApi(stored=stored, events=[incident(4)])).listen_once()
        self.assertEqual(len(self.decisions()), 2)
        self.assertEqual(read_decided(self.dir / "decisions.jsonl"), {1, 4})

    def test_one_bad_incident_does_not_stop_the_worker(self):
        api = FakeApi(events=[incident(1), incident(2)])
        loc = self.locator(api)
        calls = []

        def find(i, use_stations=True):
            calls.append(i["id"])
            if i["id"] == 1:
                raise OSError("county geocoder down")
            return [CLEAR]

        loc.finder.find = find
        loc.listen_once()
        self.assertEqual(calls, [1, 2])
        self.assertEqual([r["incident_id"] for r in self.decisions()], [2])

    def test_settings_require_an_api_and_a_known_mode(self):
        with self.assertRaises(SystemExit):
            load({})
        with self.assertRaises(SystemExit):
            load({"LOCATOR_API_URL": "http://api", "LOCATOR_MODE": "yolo"})
        self.assertEqual(load({"LOCATOR_API_URL": "http://api/"}).mode, "trial")
        with self.assertRaises(SystemExit):
            load({"LOCATOR_API_URL": "http://api", "LOCATOR_MODE": "live"})

    def test_sends_the_write_key(self):
        from unittest import mock

        from emberlog_locator.worker import Api

        captured = {}

        class Response:
            status = 200

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

        def fake_urlopen(request, timeout):
            captured.update(method=request.get_method(), key=request.get_header("X-api-key"), url=request.full_url)
            return Response()

        with mock.patch("emberlog_locator.worker.urlopen", fake_urlopen):
            self.assertEqual(Api("http://api", "secret-k").send_location(7, "1 A St", 33.4, -112.0), 200)
        self.assertEqual(captured, {"method": "PUT", "key": "secret-k", "url": "http://api/api/v1/incidents/7/location"})


if __name__ == "__main__":
    unittest.main()
