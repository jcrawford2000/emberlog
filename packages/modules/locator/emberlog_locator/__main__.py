"""python -m emberlog_locator: run the locator until stopped."""

from __future__ import annotations

import logging

from emberlog_locator import model
from emberlog_locator.candidates import Candidate, Finder
from emberlog_locator.geo import Geocoder
from emberlog_locator.settings import load
from emberlog_locator.worker import Api, Locator


def main() -> None:
    settings = load()
    logging.basicConfig(level=settings.log_level, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    for path in (settings.streets, settings.unit_areas, settings.stations, settings.instructions):
        if not path.exists():
            raise SystemExit(f"Missing {path}; see packages/modules/locator/README.md")

    finder = Finder(settings.streets, settings.stations, settings.unit_areas, Geocoder(settings.geocoder_cache))
    instructions = settings.instructions.read_text()

    def confirm(incident: dict, candidates: list[Candidate]) -> Candidate | None:
        return model.ask(
            settings.model,
            incident,
            candidates,
            instructions=instructions,
            url=settings.ollama_url,
            timeout=settings.model_timeout_seconds,
        ).candidate

    Locator(settings, finder, confirm, Api(settings.api_url, settings.api_key)).run_forever()


if __name__ == "__main__":
    main()
