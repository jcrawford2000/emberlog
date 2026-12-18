"""
Listens for incidents the geocoder couldn't place and works out where they are.

- New incidents arrive as dispatch.incident.created on GET /api/v1/sse.
- On start and after every reconnect, the last few hours are swept through
  GET /api/v1/incidents, so nothing missed while away is skipped.
- Every decision is appended to decisions.jsonl. In trial mode that is all; in live mode a
  pick is also sent with PUT /api/v1/incidents/{id}/location.
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Callable, Iterable, Iterator
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from emberlog_locator.candidates import Finder
from emberlog_locator.decide import Confirm, Decision, decide
from emberlog_locator.settings import Settings

log = logging.getLogger("emberlog_locator.worker")

PAGE_SIZE = 200
LOGGED_CANDIDATES = 5
# The stream sends a ping every 15 s; nothing for this long means the connection is dead.
STREAM_READ_TIMEOUT = 60
BACKOFF_SECONDS = (5, 10, 30, 60)


def parse_sse(lines: Iterable[str]) -> Iterator[tuple[str, str]]:
    """(event, data) for each event in a text/event-stream."""
    event, data = "message", []
    for raw in lines:
        line = raw.rstrip("\r\n")
        if not line:
            if data:
                yield event, "\n".join(data)
            event, data = "message", []
        elif line.startswith(":"):
            continue
        elif line.startswith("event:"):
            event = line[6:].strip()
        elif line.startswith("data:"):
            data.append(line[5:].removeprefix(" "))


def needs_location(incident: dict) -> bool:
    return incident.get("geocode_status") == "not_found" and bool(incident.get("address"))


class Api:
    """The few calls the locator makes."""

    def __init__(self, base_url: str, api_key: str = ""):
        self.base_url = base_url
        self.api_key = api_key

    def _url(self, path: str, **query) -> str:
        return f"{self.base_url}{path}" + (f"?{urlencode(query, doseq=True)}" if query else "")

    def incidents_since(self, since: datetime) -> list[dict]:
        """Incidents stored after `since` (UTC), newest first."""
        found: list[dict] = []
        page = 1
        while True:
            url = self._url("/api/v1/incidents", page=page, page_size=PAGE_SIZE)
            with urlopen(url, timeout=30) as response:
                body = json.load(response)
            items = body.get("items", [])
            for item in items:
                if parse_time(item.get("created_at")) >= since:
                    found.append(item)
            # The list is newest first by dispatch time; stop once a page reaches past `since`.
            oldest = min((parse_time(i.get("created_at")) for i in items), default=since)
            if len(items) < PAGE_SIZE or oldest < since:
                return found
            page += 1

    def stream(self) -> Iterator[tuple[str, str]]:
        url = self._url("/api/v1/sse", event_type="dispatch.incident.created")
        request = Request(url, headers={"Accept": "text/event-stream"})
        with urlopen(request, timeout=STREAM_READ_TIMEOUT) as response:
            log.info("Listening on %s", url)
            yield from parse_sse(line.decode("utf-8", "replace") for line in response)

    def send_location(self, incident_id: int, address: str, lat: float, lon: float) -> int:
        body = json.dumps({"address": address, "lat": lat, "lon": lon}).encode()
        request = Request(
            self._url(f"/api/v1/incidents/{incident_id}/location"),
            data=body,
            method="PUT",
            headers={"Content-Type": "application/json", "X-API-Key": self.api_key},
        )
        try:
            with urlopen(request, timeout=15) as response:
                return response.status
        except HTTPError as exc:
            return exc.code


def parse_time(value: object) -> datetime:
    if not isinstance(value, str):
        return datetime.min.replace(tzinfo=UTC)
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def decision_record(incident: dict, decision: Decision, mode: str, sent: int | None) -> dict:
    pick = decision.pick
    return {
        "decided_at": datetime.now(UTC).isoformat(),
        "mode": mode,
        "incident_id": incident["id"],
        "dispatched_at": incident.get("dispatched_at"),
        "address": incident.get("address"),
        "units": incident.get("units"),
        "transcript": incident.get("transcript"),
        "reason": decision.reason,
        "pick": asdict(pick) if pick else None,
        "model_choice": decision.model_choice,
        "candidates": [asdict(c) for c in decision.candidates[:LOGGED_CANDIDATES]],
        "seconds": decision.seconds,
        "sent": sent,
    }


def read_decided(path: Path) -> set[int]:
    """Incidents already decided, so a restart doesn't decide them again."""
    if not path.exists():
        return set()
    decided = set()
    for line in path.read_text().splitlines():
        try:
            decided.add(int(json.loads(line)["incident_id"]))
        except (ValueError, KeyError, TypeError):
            continue
    return decided


class Locator:
    def __init__(
        self,
        settings: Settings,
        finder: Finder,
        confirm: Confirm,
        api: Api,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.settings = settings
        self.finder = finder
        self.confirm = confirm
        self.api = api
        self.sleep = sleep
        self.decided = read_decided(settings.decisions)

    def handle(self, incident: dict) -> Decision | None:
        if not needs_location(incident) or incident.get("id") in self.decided:
            return None
        decision = decide(incident, self.finder, self.confirm)
        sent = None
        if decision.pick and self.settings.mode == "live":
            pick = decision.pick
            sent = self.api.send_location(incident["id"], pick.address, pick.lat, pick.lon)
            if sent not in (200, 404, 409):
                log.warning("API answered %s for incident %s", sent, incident["id"])
        self._record(incident, decision, sent)
        pick_text = decision.pick.address if decision.pick else "-"
        log.info(
            "Incident %s %r: %s -> %s (%.1fs)",
            incident["id"], incident.get("address"), decision.reason, pick_text, decision.seconds,
        )  # fmt: skip
        return decision

    def _record(self, incident: dict, decision: Decision, sent: int | None) -> None:
        self.decided.add(incident["id"])
        self.settings.data_dir.mkdir(parents=True, exist_ok=True)
        with self.settings.decisions.open("a") as out:
            out.write(json.dumps(decision_record(incident, decision, self.settings.mode, sent)) + "\n")
        self.finder.geocoder.save()

    def handle_safely(self, incident: dict) -> None:
        """One bad incident (or the county geocoder being down) must not stop the worker."""
        try:
            self.handle(incident)
        except Exception:
            log.exception("Couldn't decide incident %s", incident.get("id"))

    def sweep(self) -> None:
        since = datetime.now(UTC) - timedelta(hours=self.settings.sweep_hours)
        missed = [i for i in self.api.incidents_since(since) if needs_location(i) and i["id"] not in self.decided]
        log.info("Sweep since %s: %d to decide", since.isoformat(timespec="seconds"), len(missed))
        for incident in sorted(missed, key=lambda i: i["id"]):
            self.handle_safely(incident)

    def listen_once(self) -> None:
        """Sweep, then follow the stream until it drops."""
        events = self.api.stream()
        # Sweep only once connected (the first event, at worst a ping within 15 s), so
        # nothing falls between the sweep and the stream.
        first = next(events, None)
        if first is None:
            return
        self.sweep()
        self._on_event(*first)
        for event, data in events:
            self._on_event(event, data)

    def _on_event(self, event: str, data: str) -> None:
        if event != "dispatch.incident.created":
            return
        try:
            envelope = json.loads(data)
        except json.JSONDecodeError:
            log.warning("Unreadable event: %.200s", data)
            return
        payload = envelope.get("payload")
        if isinstance(payload, dict):
            self.handle_safely(payload)

    def run_forever(self) -> None:
        log.info("Locator started in %s mode", self.settings.mode)
        failures = 0
        while True:
            try:
                self.listen_once()
                failures = 0
                log.warning("Event stream ended; reconnecting")
            except Exception as exc:
                delay = BACKOFF_SECONDS[min(failures, len(BACKOFF_SECONDS) - 1)]
                failures += 1
                log.warning("Event stream failed (%s); retrying in %ss", exc, delay)
                self.sleep(delay)
