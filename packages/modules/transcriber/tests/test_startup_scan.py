"""Startup scan: live calls come first, and rejected clips aren't transcribed again."""

from __future__ import annotations

import asyncio
import contextlib
import os
import time
from pathlib import Path

import pytest

from emberlog.io.base import Sink, SinkResult
from emberlog.models.transcript import Transcript
from emberlog.queue.memory import InMemoryJobQueue
from emberlog.state.processed_index import ProcessedIndex
from emberlog.watch import watcher as watcher_mod
from emberlog.watch.watcher import DirectoryWatcher, WatchConfig
from emberlog.worker.consumer import Worker

DISPATCH = "Engine 154. K-Deck 6. Assault. 1234 West Main Street. Engine 154. K-Deck 6."


class FakeTranscriber:
    """Files named *dispatch* hold a dispatch; everything else is rejected."""

    def __init__(self, delay: float = 0.0):
        self.delay = delay
        self.calls: list[str] = []

    async def transcribe(self, path: Path) -> Transcript:
        self.calls.append(path.stem)
        await asyncio.sleep(self.delay)
        text = DISPATCH if "dispatch" in path.stem else "Engine 1, copy."
        return Transcript(audio_path=path, text=text, start=0.0, end=1.0)


class NullSink(Sink):
    async def process(self, *, transcript, incident, audio_path, out_dir, context=None):
        return SinkResult(ok=True)


class Rig:
    """The same wiring as app.main._run, with a fake transcriber."""

    def __init__(self, root: Path, *, delay: float = 0.0):
        self.inbox, self.processed = root / "inbox", root / "processed"
        self.day = self.inbox / "2026" / "12" / "16"
        self.day.mkdir(parents=True, exist_ok=True)
        self.q = InMemoryJobQueue()
        self.idx = ProcessedIndex(
            root / "state.sqlite", inbox_root=self.inbox, processed_root=self.processed
        )
        self.transcriber = FakeTranscriber(delay)
        self.worker = Worker(
            self.q, "T", transcriber=self.transcriber, sink=NullSink(), idx=self.idx
        )
        self.watcher = DirectoryWatcher(
            WatchConfig(inbox=self.inbox, exts={".wav"}), self.q, idx=self.idx
        )

    @property
    def calls(self) -> list[str]:
        return self.transcriber.calls

    def add(self, name: str, age_s: float = 0.0) -> Path:
        p = self.day / f"{name}.wav"
        p.write_bytes(b"RIFF" + name.encode())
        if age_s:
            t = time.time() - age_s
            os.utime(p, (t, t))
        return p

    @contextlib.asynccontextmanager
    async def running(self, *, watch: bool = True):
        task = asyncio.create_task(self.worker.run())
        if watch:
            await self.watcher.start()
        try:
            yield
        finally:
            await self.watcher.stop()
            task.cancel()

    async def scan_to_end(self) -> None:
        async with self.running(watch=False):
            await self.watcher.scan()
            await self.q.join()


@pytest.fixture(autouse=True)
def fast_checks(monkeypatch):
    monkeypatch.setattr(watcher_mod, "STABILITY_CHECK_SECS", 0.01)
    monkeypatch.setattr(watcher_mod, "SCAN_POLL_SECS", 0.01)


async def _until(cond, timeout: float = 10.0) -> None:
    deadline = time.monotonic() + timeout
    while not cond():
        assert time.monotonic() < deadline, "timed out"
        await asyncio.sleep(0.01)


@pytest.mark.asyncio
async def test_live_call_is_not_stuck_behind_the_backlog(tmp_path) -> None:
    rig = Rig(tmp_path, delay=0.05)
    for i in range(100):
        rig.add(f"old{i:03d}", age_s=1000 + i)

    async with rig.running():
        scan = asyncio.create_task(rig.watcher.scan())
        await _until(lambda: len(rig.calls) >= 2)
        rig.add("live-dispatch")
        await _until(lambda: (rig.processed / "2026/12/16/live-dispatch.wav").exists())
        assert not scan.done()
        assert len(rig.calls) < 60
        scan.cancel()


@pytest.mark.asyncio
async def test_rejected_clips_are_not_transcribed_again_after_restart(tmp_path) -> None:
    first = Rig(tmp_path)
    kept = first.add("chatter", age_s=60)
    await first.scan_to_end()
    assert first.calls == ["chatter"]
    assert kept.exists()  # still left in the inbox

    second = Rig(tmp_path)
    second.add("missed-dispatch", age_s=30)
    await second.scan_to_end()
    assert second.calls == ["missed-dispatch"]


@pytest.mark.asyncio
async def test_scan_takes_newest_first(tmp_path) -> None:
    rig = Rig(tmp_path)
    for name, age in [("oldest", 300), ("newest", 100), ("middle", 200)]:
        rig.add(name, age_s=age)
    await rig.scan_to_end()
    assert rig.calls == ["newest", "middle", "oldest"]


@pytest.mark.asyncio
async def test_file_seen_by_watcher_and_scan_runs_once(tmp_path) -> None:
    rig = Rig(tmp_path, delay=0.3)
    async with rig.running():
        rig.add("dispatch-a")  # the watcher sees this one arrive...
        await rig.watcher.scan()  # ...and the scan lists it too
        await asyncio.sleep(1.5)  # let watchdog's delayed events through
        await rig.q.join()
    assert rig.calls == ["dispatch-a"]


@pytest.mark.asyncio
async def test_rejected_clip_can_be_requeued_by_moving_it(tmp_path) -> None:
    rig = Rig(tmp_path)
    wav = rig.add("chatter")
    async with rig.running():
        await rig.watcher.scan()
        await _until(lambda: rig.idx.is_rejected(wav))
        await asyncio.sleep(1.0)
        before = len(rig.calls)
        aside = tmp_path / wav.name
        wav.rename(aside)
        await asyncio.sleep(0.1)
        aside.rename(wav)
        await _until(lambda: len(rig.calls) == before + 1)


@pytest.mark.asyncio
async def test_scan_disabled(tmp_path) -> None:
    rig = Rig(tmp_path)
    rig.watcher.cfg.scan_existing = False
    rig.add("missed-dispatch")
    await rig.scan_to_end()
    assert rig.calls == []
