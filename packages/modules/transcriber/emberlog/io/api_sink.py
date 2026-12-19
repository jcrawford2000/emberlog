from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

from emberlog.api.client import EmberlogAPIClient, IncidentIn
from emberlog.config.config import get_settings
from emberlog.io.audio_clip import encode_opus_clip

from .base import Sink, SinkResult

logger = logging.getLogger("emberlog.io.db_sink")
settings = get_settings()


def clip_window(incident: dict[str, Any]) -> tuple[float | None, float | None]:
    """The dispatch's (start, length) in seconds within its recording.

    Transmission splitting records where the dispatch sits in the WAV; the text
    splitter doesn't, so those dispatches get the whole recording (None, None).
    """
    tx = incident.get("transmission") or {}
    try:
        return float(tx["pos"]), float(tx["len"])
    except (KeyError, TypeError, ValueError):
        return None, None


@dataclass
class ApiSink(Sink):
    api_base_url = settings.api_base_url

    async def process(
        self, *, transcript, incident, audio_path: Path, out_dir: Path, context=None
    ) -> SinkResult:
        logger.debug("API Sink Processing Incident")
        api = EmberlogAPIClient(base_url=self.api_base_url, api_key=settings.api_key)
        try:
            result = await self.write_api(api, incident)
            audio_uploaded = await self.upload_audio(api, result["id"], incident, audio_path)
        finally:
            await api.close()
        return SinkResult(
            ok=True,
            extra={
                "inserted": "true",
                "rowid": str(result["id"]),
                "sha": "xx",
                "audio_uploaded": audio_uploaded,
            },
        )

    async def write_api(self, api: EmberlogAPIClient, obj: dict[str, Any]) -> dict[str, Any]:
        incident = IncidentIn(
            dispatched_at=obj["dispatched_at"],
            source_audio=obj["source_audio"],
            special_call=obj["special_call"],
            units=obj["units"],
            channel=obj["channel"],
            incident_type=obj["incident_type"],
            address=obj["address"],
            # The splitter's raw ASR text, before cleaning; older documents may not carry it.
            original_text=obj.get("original_text") or obj["cleaned_text"],
            transcript=obj["cleaned_text"],
            parsed=obj.get("parsed") or {},
        )
        logger.debug("Submitting to API")
        result = await api.create_incident(payload=incident)
        logger.debug(f"Result:{result.model_dump_json(indent=2)}")
        return result.model_dump()

    async def upload_audio(
        self,
        api: EmberlogAPIClient,
        incident_id: int,
        incident: dict[str, Any],
        audio_path: Path,
    ) -> bool:
        """Encode the dispatch's clip and upload it. Never raises: the incident is already stored.

        Network errors and 5xx responses are retried with a short backoff;
        other HTTP errors (e.g. 404, 413) are not, since retrying won't help.
        """
        cfg = get_settings()
        if not cfg.audio_upload_enabled:
            return False
        start, length = clip_window(incident)
        try:
            data = await asyncio.to_thread(
                encode_opus_clip,
                audio_path,
                start=start,
                length=length,
                bitrate=cfg.audio_opus_bitrate,
            )
        except Exception:  # pylint: disable=broad-except
            logger.exception("Could not encode audio for incident %s", incident_id)
            return False

        attempts = max(1, cfg.audio_upload_attempts)
        for attempt in range(1, attempts + 1):
            try:
                await api.upload_incident_audio(incident_id, data)
                logger.info(
                    "Uploaded %d-byte clip for incident %s", len(data), incident_id
                )
                return True
            except httpx.HTTPStatusError as e:
                if e.response.status_code < 500:
                    logger.warning(
                        "Audio upload for incident %s rejected (%s); not retrying",
                        incident_id,
                        e.response.status_code,
                    )
                    return False
                reason: str = f"HTTP {e.response.status_code}"
            except httpx.HTTPError as e:
                reason = f"{type(e).__name__}: {e}"
            if attempt < attempts:
                logger.warning(
                    "Audio upload for incident %s failed (%s); retry %d/%d",
                    incident_id,
                    reason,
                    attempt,
                    attempts - 1,
                )
                await asyncio.sleep(attempt)
        logger.error(
            "Audio upload for incident %s failed after %d attempts (%s)",
            incident_id,
            attempts,
            reason,
        )
        return False
