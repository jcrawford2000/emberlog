from datetime import datetime

from pydantic import BaseModel


class IncidentAudioOut(BaseModel):
    """Metadata returned after a clip is stored (the bytes are served separately)."""

    incident_id: int
    content_type: str
    byte_size: int
    created_at: datetime
