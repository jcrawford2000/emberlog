"""Asks a local model, through Ollama, to pick one of the candidates or none of them."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from urllib.request import Request, urlopen

from emberlog_locator.candidates import Candidate


@dataclass(frozen=True)
class Pick:
    candidate: Candidate | None
    seconds: float


def question(incident: dict, candidates: list[Candidate], show_distance: bool = True) -> str:
    lines = [
        f"Transcript: {incident['transcript']}",
        f"Address as written down: {incident['address']}",
        f"Units: {', '.join(incident['units'])}",
        "",
        "Real addresses:",
        "0. None of these",
    ]
    for number, c in enumerate(candidates, 1):
        distance = f" ({c.km} km from the unit)" if show_distance else ""
        lines.append(f"{number}. {c.address}{distance}")
    return "\n".join(lines)


def ask(model: str, incident: dict, candidates: list[Candidate], *, instructions: str,
        show_distance: bool = True, url: str = "http://127.0.0.1:11434", timeout: float = 180) -> Pick:  # fmt: skip
    if not candidates:
        return Pick(None, 0.0)
    body = {
        "model": model,
        "stream": False,
        "think": False,
        "keep_alive": "2m",
        "options": {"temperature": 0, "num_ctx": 4096, "num_predict": 60},
        "format": {
            "type": "object",
            "properties": {"choice": {"type": "integer", "enum": list(range(len(candidates) + 1))}},
            "required": ["choice"],
        },
        "messages": [
            {"role": "system", "content": instructions},
            {"role": "user", "content": question(incident, candidates, show_distance)},
        ],
    }
    request = Request(f"{url}/api/chat", json.dumps(body).encode(), {"Content-Type": "application/json"})
    started = time.monotonic()
    with urlopen(request, timeout=timeout) as response:
        content = json.load(response)["message"]["content"]
    choice = json.loads(content)["choice"]
    return Pick(candidates[choice - 1] if choice else None, round(time.monotonic() - started, 2))
