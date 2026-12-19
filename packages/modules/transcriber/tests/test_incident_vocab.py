from __future__ import annotations

import json
from pathlib import Path

import pytest

from emberlog.cleaning.cleaner import _VOCAB, clean_transcript
from emberlog.cleaning.vocab_loader import match_incident_type
from emberlog.models import Transcript

REGION = Path(__file__).resolve().parents[1] / "regions" / "phoenix-regional"


def test_incident_type_phrases_have_no_stray_whitespace() -> None:
    data = json.loads((REGION / "incident_types.json").read_text())
    bad = [
        item.get("code")
        for item in data["incident_types"]
        for phrase in [item.get("canonical_phrase", ""), *item.get("aliases", [])]
        if phrase != phrase.strip()
    ]
    assert bad == []


@pytest.mark.parametrize(
    ("residual", "canonical", "code"),
    [
        ("Fall Injury", "Fall injury", "FALL"),
        ("Difficulty breathing", "Difficulty breathing", "DB"),
        ("Seizure", "Seizure", "SEIZ"),
        ("Heart Problem", "Heart problem", "HA"),
        ("Heart problems", "Heart problem", "HA"),
    ],
)
def test_common_incident_types_match(residual: str, canonical: str, code: str | None) -> None:
    match = match_incident_type(residual, _VOCAB)
    assert match is not None
    assert match[0] == canonical
    if code:
        assert match[1] == code


def test_stage_for_pd_is_a_modifier() -> None:
    from emberlog.cleaning.cleaner import clean_transcript
    from emberlog.models import Transcript

    t = Transcript(
        audio_path=Path("/x/a.wav"),
        text="Engine 9, K-Deck 8. Overdose, stage for PD, 1702 West Pierson Street. Engine 9, K-Deck 8.",
    )
    c = clean_transcript(t)
    assert c.incident_type == "Overdose"
    assert c.address == "1702 W Pierson St"
    assert c.parsed["stage_for_pd"] is True


@pytest.mark.parametrize("heard", ["Free fire", "free fire", "Freefire"])
def test_free_fire_mishearing_corrected_to_tree_fire(heard: str) -> None:
    t = Transcript(
        audio_path=Path("/x/1795-1-call_1.wav"),
        text=f"Engine 9. K-Deck 8. {heard}. 1500 West Main Street. Engine 9. K-Deck 8",
    )
    c = clean_transcript(t)
    assert c.incident_type is not None
    assert c.incident_type.lower() == "tree fire"


@pytest.mark.parametrize("heard", ["Salt", "salt"])
def test_salt_mishearing_corrected_to_assault(heard: str) -> None:
    # Incident 410319: Whisper dropped the leading "As" of "Assault".
    t = Transcript(
        audio_path=Path("/x/a.wav"),
        text=f"Ladder 10 K-Deck 9 {heard} 1921 West Clarendon Avenue Ladder 10 K-Deck 9",
    )
    c = clean_transcript(t)
    assert c.incident_type == "Assault"
    assert c.address == "1921 W Clarendon Ave"


def test_czech_welfare_mishearing_corrected_to_check_welfare() -> None:
    # Incident 410298.
    t = Transcript(
        audio_path=Path("/x/a.wav"),
        text="Engine 903 K-Deck 8 Czech Welfare 1637 West Garfield Street Engine 903 K-Deck 8",
    )
    c = clean_transcript(t)
    assert c.incident_type == "Check welfare"
    assert c.address == "1637 W Garfield St"


def test_fresh_fire_mishearing_corrected_to_fence_fire() -> None:
    # Incident 410329.
    t = Transcript(
        audio_path=Path("/x/a.wav"),
        text="Ladder 281 Fire Channel A12 Fresh Fire Boston Street and Catalina Street "
        "Ladder 281 Fire Channel A12",
    )
    c = clean_transcript(t)
    assert c.incident_type == "Fence fire"
