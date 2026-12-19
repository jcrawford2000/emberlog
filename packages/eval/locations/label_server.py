"""
Local page for confirming, by ear, where each test dispatch really was.

    python locations/label_server.py --reference /mnt/data/emberlog/eval_location --port 8766

Stdlib only, binds 127.0.0.1. Saves each answer straight into testset.json. Suggestions
are listed alphabetically, so the page never hints which one the rules or a model prefer.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from geo import Geocoder

HERE = Path(__file__).resolve().parent
KINDS = {"address", "unclear", "no_address"}


class TestSet:
    def __init__(self, path: Path):
        self.path = path
        self.data = json.loads(path.read_text())
        self.items = {item["id"]: item for item in self.data["items"]}
        self.lock = threading.Lock()

    def answer(self, incident_id: int, answer: dict | None) -> None:
        with self.lock:
            self.items[incident_id]["answer"] = clean(answer) if answer else None
            temporary = self.path.with_suffix(".tmp")
            temporary.write_text(json.dumps(self.data, indent=1))
            os.replace(temporary, self.path)


def clean(answer: dict) -> dict:
    if answer.get("kind") not in KINDS:
        raise ValueError(f"kind must be one of {sorted(KINDS)}")
    if answer["kind"] != "address":
        return {"kind": answer["kind"]}
    address = str(answer.get("address", "")).strip()
    if not address:
        raise ValueError("an address is needed")
    point = answer.get("point")
    return {
        "kind": "address",
        "address": address,
        "point": [float(point[0]), float(point[1])] if point else None,
    }


def make_handler(tests: TestSet, geocoder: Geocoder, audio: Path, port: int):
    page = (HERE / "label.html").read_bytes()
    own_hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, status: int, body: bytes, kind: str = "application/json", **headers):
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            for name, value in headers.items():
                self.send_header(name.replace("_", "-"), value)
            self.end_headers()
            self.wfile.write(body)

        def json(self, status: int, value) -> None:
            self.reply(status, json.dumps(value).encode())

        def do_GET(self):
            url = urlparse(self.path)
            if url.path == "/":
                return self.reply(200, page, "text/html; charset=utf-8")
            if url.path == "/api/items":
                return self.json(200, tests.data["items"])
            if url.path == "/api/look-up":
                text = parse_qs(url.query).get("text", [""])[0].strip()[:100]
                try:
                    found = geocoder.candidates(text) if text else []
                except OSError:
                    return self.json(502, {"error": "The county address service didn't answer"})
                geocoder.save()
                exact = [f for f in found if f["type"] in ("PointAddress", "StreetAddress", "StreetInt")]
                return self.json(200, exact)
            match = re.fullmatch(r"/audio/(\d+)", url.path)
            if match and int(match[1]) in tests.items:
                return self.audio(audio / f"{match[1]}.ogg")
            return self.json(404, {"error": "not found"})

        def audio(self, path: Path):
            data = path.read_bytes()
            wanted = re.match(r"bytes=(\d+)-(\d*)", self.headers.get("Range") or "")
            if not wanted:
                return self.reply(200, data, "audio/ogg", Accept_Ranges="bytes")
            start = int(wanted[1])
            end = min(int(wanted[2] or len(data)), len(data) - 1)
            return self.reply(
                206, data[start : end + 1], "audio/ogg", Content_Range=f"bytes {start}-{end}/{len(data)}"
            )

        def do_POST(self):
            # Only this page may save: refuse requests another website makes the browser send.
            if self.headers.get("Host") not in own_hosts or self.headers.get("Content-Type") != "application/json":
                return self.json(403, {"error": "forbidden"})
            match = re.fullmatch(r"/api/answer/(\d+)", self.path)
            if not match or int(match[1]) not in tests.items:
                return self.json(404, {"error": "not found"})
            try:
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
                tests.answer(int(match[1]), body)
            except (ValueError, TypeError, IndexError, AttributeError) as error:
                return self.json(400, {"error": str(error)})
            return self.json(200, tests.items[int(match[1])])

    return Handler


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    parser.add_argument("--testset", type=Path, default=HERE / "testset.json")
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument("--port", type=int, default=8766)
    args = parser.parse_args()

    tests = TestSet(args.testset)
    geocoder = Geocoder(args.reference / "lookup_cache.json")
    handler = make_handler(tests, geocoder, args.reference / "audio", args.port)
    print(f"{len(tests.items)} dispatches: http://127.0.0.1:{args.port}/", flush=True)
    ThreadingHTTPServer(("127.0.0.1", args.port), handler).serve_forever()


if __name__ == "__main__":
    main()
