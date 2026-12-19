from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent.parent.parent


class Settings(BaseSettings):
    # database_url: str
    postgres_host: str = "localhost"
    postgres_port: int = 5432
    postgres_user: str = "postgres"
    postgres_password: str = "password"
    postgres_db: str = "emberlog"
    postgres_pool_min_size: int = 1
    postgres_pool_max_size: int = 5

    log_level: str = "INFO"
    enable_file_logging: bool = False
    
    notifier_base_url: str = "http://localhost:8090"
    mqtt_host: str = "mosquitto.pi-rack.com"
    mqtt_port: int = 1883
    mqtt_topic_prefix: str = "emberlog/trunkrecorder"
    mqtt_username: str | None = None
    mqtt_password: str | None = None
    mqtt_tls: bool = False

    max_decoderate: float = 40.0
    rates_topic_suffix: str = "rates"
    recorders_topic_suffix: str = "recorders"
    calls_active_topic_suffix: str = "calls_active"
    # trunk-recorder instance the traffic endpoints read when the caller
    # doesn't pass ?instance_id= (must match the instance_id in its MQTT payloads)
    traffic_default_instance_id: str = "trunk-recorder"
    # decode-rate rows not updated within this many seconds are left out of
    # /traffic/summary (e.g. sites removed from trunk-recorder's config). Rates
    # normally arrive every few seconds.
    traffic_decode_site_stale_seconds: int = 600

    # Writers (transcriber, locator) must send X-API-Key with this value. Empty
    # refuses every write. Set it from the emberlog-api-secrets Secret.
    api_write_key: str = ""

    # dispatch audio clips (PUT/GET /incidents/{id}/audio)
    incident_audio_retention_days: int = 30
    incident_audio_max_bytes: int = 2_000_000

    # address lookup for new incidents. Set GEOCODER_URL to "" to turn it off.
    geocoder_url: str = (
        "https://gis.maricopa.gov/arcgis/rest/services/Geocode/"
        "MaricopaCountyGeocodeService/GeocodeServer/findAddressCandidates"
    )
    # Longest a new incident waits for its location before being stored without
    # one. Keep it well under the transcriber's 10 s request timeout.
    geocoder_timeout_seconds: float = 3.0
    # Inferred locations (PUT /incidents/{id}/location) must fall inside this
    # box: min_lat, min_lon, max_lat, max_lon. Default covers Maricopa and
    # Pinal counties.
    location_bounds: tuple[float, float, float, float] = (32.4, -113.4, 34.1, -110.4)
    # A new dispatch links to an incident at the same address dispatched up to
    # this many minutes before it (roadmap Phase 5).
    incident_link_window_minutes: int = 120

    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        
    )


settings = Settings()  # type: ignore[call-arg]
