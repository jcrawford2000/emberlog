"""Configuration, from environment variables (see .env.example)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

# packages/modules/transcriber/regions/phoenix-regional, next to this module in the repo.
DEFAULT_REGION_DIR = Path(__file__).resolve().parents[2] / "transcriber" / "regions" / "phoenix-regional"

Mode = Literal["trial", "live"]


@dataclass(frozen=True)
class Settings:
    api_url: str
    # The API's write key (its API_WRITE_KEY), sent as X-API-Key with each pick.
    api_key: str
    # trial: log each decision and send nothing. live: also send picks to the API.
    mode: Mode
    # streets.json and unit_areas.json (built by build_reference), plus the geocoder
    # cache and decisions.jsonl the locator writes.
    data_dir: Path
    # fire_stations.json and locator_instructions.md.
    region_dir: Path
    ollama_url: str
    model: str
    model_timeout_seconds: float
    # On start and after each reconnect, look back this far for incidents missed.
    sweep_hours: float
    log_level: str

    @property
    def streets(self) -> Path:
        return self.data_dir / "streets.json"

    @property
    def unit_areas(self) -> Path:
        return self.data_dir / "unit_areas.json"

    @property
    def geocoder_cache(self) -> Path:
        return self.data_dir / "geocoder_cache.json"

    @property
    def decisions(self) -> Path:
        return self.data_dir / "decisions.jsonl"

    @property
    def stations(self) -> Path:
        return self.region_dir / "fire_stations.json"

    @property
    def instructions(self) -> Path:
        return self.region_dir / "locator_instructions.md"


def load(env: dict[str, str] | None = None) -> Settings:
    env = dict(os.environ if env is None else env)
    api_url = env.get("LOCATOR_API_URL", "").rstrip("/")
    if not api_url:
        raise SystemExit("LOCATOR_API_URL is required, e.g. http://emberlog-api.example:8080")
    mode = env.get("LOCATOR_MODE", "trial")
    if mode not in ("trial", "live"):
        raise SystemExit(f"LOCATOR_MODE must be trial or live, not {mode!r}")
    if mode == "live" and not env.get("LOCATOR_API_KEY"):
        raise SystemExit("LOCATOR_API_KEY is required in live mode: the API refuses writes without it")
    return Settings(
        api_url=api_url,
        api_key=env.get("LOCATOR_API_KEY", ""),
        mode=mode,  # type: ignore[arg-type]
        data_dir=Path(env.get("LOCATOR_DATA_DIR", "/mnt/data/emberlog/locator")),
        region_dir=Path(env.get("LOCATOR_REGION_DIR", str(DEFAULT_REGION_DIR))),
        ollama_url=env.get("LOCATOR_OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/"),
        model=env.get("LOCATOR_MODEL", "qwen3.5:4b"),
        model_timeout_seconds=float(env.get("LOCATOR_MODEL_TIMEOUT_SECONDS", "60")),
        sweep_hours=float(env.get("LOCATOR_SWEEP_HOURS", "2")),
        log_level=env.get("LOCATOR_LOG_LEVEL", "INFO").upper(),
    )
