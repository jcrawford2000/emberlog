from datetime import datetime
from zoneinfo import ZoneInfo
from typing import List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_serializer


PHOENIX_TZ = ZoneInfo("America/Phoenix")


def serialize_phoenix_wall_time(value: datetime) -> str:
    """Serialize dispatch wall time with the Phoenix timezone offset."""
    return value.replace(tzinfo=PHOENIX_TZ).isoformat()


class IncidentIn(BaseModel):
    dispatched_at: datetime
    special_call: bool = False
    units: Optional[List[str]]
    channel: Optional[str]
    incident_type: Optional[str]
    address: Optional[str]
    source_audio: str
    original_text: Optional[str] = None
    transcript: Optional[str]
    parsed: Optional[dict] = None


class LinkTarget(BaseModel):
    url: str = Field(alias="_url")
    model_config = ConfigDict(populate_by_name=True)


class Links(BaseModel):
    self: LinkTarget


class NewIncident(BaseModel):
    id: int
    created_at: datetime
    links: Links


class IncidentOut(BaseModel):
    id: int
    dispatched_at: datetime
    special_call: bool = False
    units: Optional[List[str]]
    channel: Optional[str]
    incident_type: Optional[str]
    address: Optional[str]
    source_audio: str
    original_text: Optional[str] = None
    transcript: Optional[str]
    parsed: Optional[dict] = None
    created_at: datetime
    # WGS 84 degrees, set only when geocode_status is "ok" or "inferred".
    lat: Optional[float] = None
    lon: Optional[float] = None
    # None when the address was never looked up.
    geocode_status: Optional[Literal["ok", "inferred", "not_found", "error"]] = None
    # The real address lat/lon belong to, set only when geocode_status is
    # "inferred". `address` stays what was heard.
    inferred_address: Optional[str] = None
    # The first incident at the same address that this dispatch adds to; None
    # when it starts its own. Never itself linked: links don't nest.
    parent_incident_id: Optional[int] = None
    # Dispatches that link to this incident, oldest first.
    linked_incident_ids: List[int] = Field(default_factory=list)

    @field_serializer("dispatched_at")
    def serialize_dispatched_at(self, value: datetime) -> str:
        return serialize_phoenix_wall_time(value)


class IncidentLocationIn(BaseModel):
    """A location inferred for an incident the geocoder couldn't place."""

    address: str = Field(min_length=1, max_length=200)
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)


class IncidentListOut(BaseModel):
    items: List[IncidentOut]
    total: int
    page: int
    page_size: int
