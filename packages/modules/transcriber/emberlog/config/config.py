"""Configuration Class for centralized configuration (via .env file)"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Iterable

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent.parent


class Settings(BaseSettings):
    """Settings Class for centralized configuration"""

    # Directories
    inbox_dir: Path = Path("/data/emberlog/inbox")
    outbox_dir: Path = Path("/data/emberlog/outbox")

    # JSON Lines ledger file path
    ledger_path: Path = Path("/data/emberlog/ledger.jsonl")

    # File handling
    # Allow CSV via env like EMBERLOG_AUDIO_EXTENSIONS=.wav,.mp3
    audio_extensions: tuple[str, ...] = (".wav", ".mp3")
    api_base_url: str = "http://localhost:8080/api/v1"
    # The API's write key (its API_WRITE_KEY), sent as X-API-Key. Without it the
    # API refuses new incidents and audio.
    api_key: str = ""
    # Post incidents to the API. Set false to run outbox-only (e.g. shadow mode).
    api_sink_enabled: bool = True
    # After posting an incident, upload its dispatch's audio (Opus) so the web
    # app can play it. Failures are logged and never block the incident.
    audio_upload_enabled: bool = True
    # ~28 KB per dispatch; about 1.8 GB in the API at ~2,100 dispatches/day x 30 days
    audio_opus_bitrate: str = "16k"
    audio_upload_attempts: int = 3

    # Dispatch splitting: "text" (channel bookends in the transcript) or
    # "transmissions" (one dispatch per transmission in trunk-recorder's call
    # JSON sidecar, falling back to "text" when the sidecar is missing).
    split_mode: str = "text"
    # Transmissions shorter than this are key-ups/noise and are skipped.
    transmission_min_s: float = 1.5
    # How long to wait for the sidecar if the WAV arrives first.
    sidecar_wait_s: float = 10.0

    # Concurrency
    concurrency: int = 2
    max_workers: int = 2

    # Queueing
    queue_maxsize: int = 0  # 0 = unbounded

    # Scanning
    scan_existing_on_start: bool = True

    # Transcriber backend: "dummy" or future options
    transcriber_backend: str = "dummy"

    # Logging
    log_level: str = "INFO"

    # Whisper Settings
    whisper_mode: str = "fast"
    whisper_model: str = "large-v3"
    whisper_device: str = "cuda"
    whisper_compute_type: str = "float16"
    whisper_vad_filter: bool = True
    whisper_vad_parameters: str = "{'min_silence_duration_ms': 250}"
    whisper_beam_size: int = 5
    whisper_language: str = "en"
    whisper_best_of: int = 8
    whisper_temperature: float = 0.0
    whisper_initial_prompt: str = (
        "Phoenix metro fire dispatch. Terms: K-Deck, Battalion, Engine, Ladder, Ladder Tender, Rescue, Medic, HazMat. Street names: Civic Center Plaza, Watson, Yuma, Buckeye. Spell out channels like 'K-Deck 10'."
    )
    whisper_no_speech_threshold: float = 0.3
    whisper_log_prob_threshold: float = -1.2
    whisper_compression_ratio_threshold: float = 2.8
    whisper_word_timestamps: bool = False

    # whisper.cpp backend (EMBERLOG_TRANSCRIBER_BACKEND=whisper_cpp).
    # Decoding parameters reuse the whisper_* settings above.
    whisper_cpp_url: str = "http://127.0.0.1:8080"
    whisper_cpp_timeout_s: float = 120.0

    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env", env_prefix="EMBERLOG_", extra="ignore"
    )

    @field_validator("inbox_dir", "outbox_dir", "ledger_path", mode="before")
    @classmethod
    def expand_path(cls, v):
        """Field Validator for Paths"""
        return Path(v).expanduser().resolve()

    @field_validator("audio_extensions", mode="before")
    @classmethod
    def parse_exts(cls, v: Iterable[str] | str):
        if isinstance(v, str):
            # normalize CSV string, ignore spaces
            items = [s.strip().lower() for s in v.split(",") if s.strip()]
            return tuple(items) if items else (".wav", ".mp3")
        return tuple(v) if v else (".wav", ".mp3")


settings = Settings()
# Ensure Directories Exist
settings.inbox_dir.mkdir(parents=True, exist_ok=True)
settings.outbox_dir.mkdir(parents=True, exist_ok=True)
settings.ledger_path.parent.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    return Settings()
