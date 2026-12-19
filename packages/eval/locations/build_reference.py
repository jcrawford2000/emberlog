"""
Builds the street and station reference files used to recover failed locations.

Dev/eval only, stdlib only. Inputs are downloaded by hand and stay outside git:
  --streets  Census TIGER/Line address ranges, unzipped (.shp and .dbf), one per county:
             04013 is Maricopa, 04021 is Pinal (which holds the city of Maricopa)
  --stations JSON {"<station number>": [lat, lon]}
  --incidents JSON lines of stored incidents (units, lat, lon), for where each unit works

Writes <out>/streets.json:  {"E Creosote Dr": [[low, high, lat, lon, zip], ...one per block side], ...}
       <out>/stations.json: copied through, sorted.
       <out>/unit_areas.json: {"Medic 283": [lat, lon, km holding 90% of its incidents, incidents]}
"""

from __future__ import annotations

import argparse
import json
import re
import struct
from collections import defaultdict
from pathlib import Path
from statistics import median

from geo import distance_km

MIN_INCIDENTS = 8


def read_dbf(path: Path):
    data = path.read_bytes()
    count, header_len, record_len = struct.unpack("<IHH", data[4:12])
    fields, pos, offset = [], 32, 1
    while data[pos] != 0x0D:
        name = data[pos : pos + 11].split(b"\0")[0].decode()
        size = data[pos + 16]
        fields.append((name, offset, size))
        offset += size
        pos += 32
    for i in range(count):
        row = data[header_len + i * record_len : header_len + (i + 1) * record_len]
        yield {n: row[o : o + s].decode("utf-8", "replace").strip() for n, o, s in fields}


def read_midpoints(path: Path):
    """(lat, lon) of the middle vertex of each polyline."""
    data = path.read_bytes()
    pos = 100
    while pos < len(data):
        _, words = struct.unpack(">II", data[pos : pos + 8])
        body = pos + 8
        parts, points = struct.unpack("<II", data[body + 36 : body + 44])
        start = body + 44 + 4 * parts
        x, y = struct.unpack("<dd", data[start + 16 * (points // 2) : start + 16 * (points // 2) + 16])
        yield round(y, 5), round(x, 5)
        pos = body + 2 * words


def house_number(text: str) -> int | None:
    match = re.search(r"\d+$", text)
    return int(match[0]) if match else None


def build_streets(stems: list[Path]) -> dict[str, list[list]]:
    streets: dict[str, list[list]] = defaultdict(list)
    for stem in stems:
        rows = read_dbf(stem.with_suffix(".dbf"))
        for row, (lat, lon) in zip(rows, read_midpoints(stem.with_suffix(".shp")), strict=True):
            if not row["FULLNAME"]:
                continue
            for side in "LR":
                ends = [house_number(row[f"{side}FROMHN"]), house_number(row[f"{side}TOHN"])]
                if None not in ends:
                    streets[row["FULLNAME"]].append([min(ends), max(ends), lat, lon, row[f"ZIP{side}"]])
    return dict(streets)


def build_unit_areas(incidents: Path) -> dict[str, list[float]]:
    places: dict[str, list[tuple[float, float]]] = defaultdict(list)
    for line in incidents.read_text().splitlines():
        row = json.loads(line)
        if row["lat"] is not None:
            for unit in row["units"]:
                places[unit].append((row["lat"], row["lon"]))
    areas = {}
    for unit, points in sorted(places.items()):
        if len(points) < MIN_INCIDENTS:
            continue
        centre = (median(p[0] for p in points), median(p[1] for p in points))
        distances = sorted(distance_km(centre, p) for p in points)
        radius = distances[int(0.9 * len(distances)) - 1]
        areas[unit] = [round(centre[0], 5), round(centre[1], 5), round(radius, 1), len(points)]
    return areas


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    parser.add_argument("--streets", type=Path, nargs="+", required=True, help="the .shp files")
    parser.add_argument("--stations", type=Path, required=True)
    parser.add_argument("--incidents", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()

    args.out.mkdir(parents=True, exist_ok=True)
    streets = build_streets(args.streets)
    (args.out / "streets.json").write_text(json.dumps(streets, sort_keys=True))
    stations = json.loads(args.stations.read_text())
    ordered = {k: stations[k] for k in sorted(stations, key=int)}
    (args.out / "stations.json").write_text(json.dumps(ordered, indent=1))
    areas = build_unit_areas(args.incidents)
    (args.out / "unit_areas.json").write_text(json.dumps(areas, indent=1))
    print(f"{len(areas)} unit areas, "
          f"{len(streets)} streets, {sum(map(len, streets.values()))} ranges, {len(ordered)} stations")


if __name__ == "__main__":
    main()
