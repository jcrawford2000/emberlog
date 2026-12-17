"""Encode a dispatch's audio as Opus for upload to the API."""

from __future__ import annotations

import logging
import subprocess
from pathlib import Path

logger = logging.getLogger("emberlog.io.audio_clip")


def encode_opus_clip(
    src: Path,
    *,
    start: float | None = None,
    length: float | None = None,
    bitrate: str = "16k",
) -> bytes:
    """Return ``src`` (or the ``start``/``length`` window of it, in seconds) as Opus in Ogg.

    Mono, tuned for speech. The audio is kept as recorded: no tone trim or
    resampling beyond what Opus needs, so the clip sounds like the radio did.
    """
    cmd = ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error"]
    if start is not None:
        cmd += ["-ss", f"{start:.3f}"]
    if length is not None:
        cmd += ["-t", f"{length:.3f}"]
    cmd += [
        "-i",
        str(src),
        "-vn",
        "-ac",
        "1",
        "-c:a",
        "libopus",
        "-b:a",
        bitrate,
        "-application",
        "voip",
        "-f",
        "ogg",
        "pipe:1",
    ]
    proc = subprocess.run(cmd, capture_output=True, check=False)
    if proc.returncode != 0 or not proc.stdout:
        raise RuntimeError(
            f"ffmpeg could not encode {src} to Opus "
            f"(exit {proc.returncode}): {proc.stderr.decode(errors='replace').strip()[:300]}"
        )
    logger.debug("Encoded %s (%s+%s s) to %d bytes of Opus", src, start, length, len(proc.stdout))
    return proc.stdout
