from __future__ import annotations

import hashlib
import logging
import shutil
import sqlite3
from pathlib import Path
from typing import Iterable


class ProcessedIndex:
    def __init__(
        self,
        state_path: Path,
        *,
        inbox_root: Path | None = None,
        processed_root: Path | None = None,
    ):
        self.logger = logging.getLogger("emberlog.state.ProcessedIndex")
        self.logger.info("ProcessedIndex Initializing")
        self.state_dir = Path(state_path)
        self.logger.debug(f"State Dir:{self.state_dir}")
        if self.state_dir.suffix == ".sqlite":
            self.db_path = self.state_dir
        else:
            self.db_path = self.state_dir / "processed.sqlite"
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.inbox_root = Path(inbox_root) if inbox_root else Path("/data/emberlog/inbox")
        self.processed_root = (
            Path(processed_root) if processed_root else Path("/data/emberlog/processed")
        )
        self.logger.debug("Connecting to sqlite db")
        self.db = sqlite3.connect(self.db_path)
        self.db.execute(
            """
      CREATE TABLE IF NOT EXISTS processed (
        fingerprint TEXT PRIMARY KEY,
        path TEXT NOT NULL,
        size INTEGER NOT NULL,
        mtime_ns INTEGER NOT NULL,
        processed_at INTEGER NOT NULL
      ) WITHOUT ROWID
    """
        )
        # Recordings that were transcribed but held no dispatch. They stay in the
        # inbox, so the startup scan needs this to avoid transcribing them again.
        self.db.execute(
            """
      CREATE TABLE IF NOT EXISTS rejected (
        fingerprint TEXT PRIMARY KEY,
        path TEXT NOT NULL,
        rejected_at INTEGER NOT NULL
      ) WITHOUT ROWID
    """
        )
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=NORMAL")

    @staticmethod
    def fingerprint(path: Path) -> str:
        st = path.stat()
        h = hashlib.sha1(f"{path}|{st.st_size}|{st.st_mtime_ns}".encode()).hexdigest()
        return h[:16]

    def is_processed(self, path: Path) -> bool:
        self.logger.debug("[%s] Getting Fingerprint for %s", path.stem, path)
        fp = self.fingerprint(path)
        self.logger.debug("[%s] Checking if already processed", path.stem)
        cur = self.db.execute("SELECT 1 FROM processed WHERE fingerprint=?", (fp,))
        result = cur.fetchone() is not None
        self.logger.debug("[%s] Result:%s", path.stem, result)
        if result:
            try:
                relative_path = path.relative_to(self.inbox_root)
            except ValueError:
                relative_path = path.name
            dest = self.processed_root / relative_path
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(path), str(dest))
            self.logger.debug("[%s] Moved %s to processed folder", path.stem, path.name)
        return result

    def mark_processed(self, path: Path) -> None:
        self.logger.debug("[%s] Marking %s as processed", path.stem, path)
        st = path.stat()
        self.logger.debug("[%s] Generating fingerprint", path.stem)
        fp = self.fingerprint(path)
        self.logger.debug("[%s] Adding to db", path.stem)
        self.db.execute(
            "INSERT OR REPLACE INTO processed(fingerprint, path, size, mtime_ns, processed_at) VALUES (?,?,?,?,strftime('%s','now'))",
            (fp, str(path), st.st_size, st.st_mtime_ns),
        )
        self.db.commit()
        try:
            relative_path = path.relative_to(self.inbox_root)
        except ValueError:
            relative_path = path.name
        dest = self.processed_root / relative_path
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(path), str(dest))
        self.logger.debug("[%s] Moved %s to processed folder", path.stem, path.name)

    def is_rejected(self, path: Path) -> bool:
        """True if this exact file was already transcribed and held no dispatch."""
        cur = self.db.execute(
            "SELECT 1 FROM rejected WHERE fingerprint=?", (self.fingerprint(path),)
        )
        return cur.fetchone() is not None

    def mark_rejected(self, path: Path) -> None:
        """Remember that this file holds no dispatch. The file is left where it is."""
        self.db.execute(
            "INSERT OR REPLACE INTO rejected(fingerprint, path, rejected_at) VALUES (?,?,strftime('%s','now'))",
            (self.fingerprint(path), str(path)),
        )
        self.db.commit()

    def bulk_mark_processed(self, paths: Iterable[Path]) -> None:
        rows = []
        for p in paths:
            st = p.stat()
            rows.append((self.fingerprint(p), str(p), st.st_size, st.st_mtime_ns))
        self.db.executemany(
            "INSERT OR REPLACE INTO processed(fingerprint, path, size, mtime_ns, processed_at) VALUES (?,?,?,?,strftime('%s','now'))",
            rows,
        )
        self.db.commit()
