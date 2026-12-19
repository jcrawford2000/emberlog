"""
Draws a random sample of dispatches whose address could not be located, with their audio.

    python locations/build_testset.py --incidents <export.jsonl> \
        --reference /mnt/data/emberlog/eval_location --out locations/testset.json

Clips are saved to <reference>/audio, outside git. Answers start empty; label_server.py
fills them in. An existing test set is never overwritten; with --refresh only its
suggestion lists are looked up again. Stop label_server.py first, as it keeps its own copy.
"""

from __future__ import annotations

import argparse
import json
import random
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import urlopen

from candidates import Finder, as_dicts
from geo import Geocoder

SEED = 16
FIELDS = ("id", "address", "units", "incident_type", "transcript")


def download_clip(api: str, incident_id: int, folder: Path) -> bool:
    path = folder / f"{incident_id}.ogg"
    if not path.exists():
        try:
            with urlopen(f"{api}/api/v1/incidents/{incident_id}/audio", timeout=20) as response:
                path.write_bytes(response.read())
        except HTTPError as error:
            if error.code == 404:
                return False
            raise
    return True


def refresh(path: Path, reference: Path) -> None:
    data = json.loads(path.read_text())
    geocoder = Geocoder(reference / "geocoder_cache.json")
    finder = Finder(reference, geocoder)
    for item in data["items"]:
        item["candidates"] = as_dicts(finder.find(item))
    geocoder.save()
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, indent=1))
    temporary.replace(path)
    print(f"refreshed {len(data['items'])} lists")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    parser.add_argument("--incidents", type=Path)
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--api", help="base URL of the Emberlog API")
    parser.add_argument("--first-id", type=int, help="oldest incident that has a clip")
    parser.add_argument("--size", type=int, default=150)
    parser.add_argument("--include", type=int, nargs="*", default=[], help="incident ids to add")
    parser.add_argument("--refresh", action="store_true", help="look the suggestions up again")
    args = parser.parse_args()
    if args.refresh:
        return refresh(args.out, args.reference)
    if None in (args.incidents, args.first_id, args.api):
        parser.error("--incidents, --first-id and --api are needed for a new test set")
    if args.out.exists():
        parser.error(f"{args.out} already exists; its answers would be lost")

    rows = [json.loads(line) for line in args.incidents.read_text().splitlines()]
    failed = [r for r in rows if r["status"] == "not_found" and r["id"] >= args.first_id]
    # One per address, so a busy address isn't counted several times.
    unique = {r["address"].lower(): r for r in sorted(failed, key=lambda r: -r["id"])}
    chosen = [r for r in failed if r["id"] in args.include]
    taken = {r["address"].lower() for r in chosen}
    pool = [r for key, r in sorted(unique.items()) if key not in taken]
    random.Random(SEED).shuffle(pool)

    audio = args.reference / "audio"
    audio.mkdir(exist_ok=True)
    geocoder = Geocoder(args.reference / "geocoder_cache.json")
    finder = Finder(args.reference, geocoder)
    items = []
    for row in chosen + pool:
        if len(items) == args.size:
            break
        if not download_clip(args.api, row["id"], audio):
            continue
        item = {field: row[field] for field in FIELDS}
        item["requested"] = row["id"] in args.include
        item["candidates"] = as_dicts(finder.find(row))
        item["answer"] = None
        items.append(item)
        if len(items) % 25 == 0:
            geocoder.save()
            print(f"{len(items)}/{args.size}", flush=True)
    geocoder.save()
    args.out.write_text(json.dumps({"failed_in_period": len(failed), "items": items}, indent=1))
    print(f"{len(items)} dispatches from {len(failed)} failures ({len(unique)} different addresses)")


if __name__ == "__main__":
    main()
