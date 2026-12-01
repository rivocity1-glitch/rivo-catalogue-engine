import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from app.core.config import get_settings


class CandidateStore:
    """Temporary processing queue only; approved catalogue data remains in Supabase."""

    def __init__(self) -> None:
        settings = get_settings()
        self.root = Path(settings.local_data_dir)
        self.root.mkdir(parents=True, exist_ok=True)
        self.database = self.root / "candidates.sqlite3"
        self.images = self.root / "images"
        self.images.mkdir(exist_ok=True)
        self._initialize()

    def _connect(self):
        connection = sqlite3.connect(self.database)
        connection.row_factory = sqlite3.Row
        return connection

    def _initialize(self) -> None:
        with self._connect() as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS image_candidates (
                    id TEXT PRIMARY KEY,
                    original_filename TEXT NOT NULL,
                    stored_filename TEXT NOT NULL,
                    sha256 TEXT NOT NULL,
                    perceptual_hash TEXT NOT NULL,
                    width INTEGER NOT NULL,
                    height INTEGER NOT NULL,
                    source TEXT,
                    source_url TEXT,
                    rights_status TEXT NOT NULL DEFAULT 'unknown',
                    rights_note TEXT,
                    suggested_product_id TEXT,
                    status TEXT NOT NULL DEFAULT 'pending',
                    created_at TEXT NOT NULL,
                    metadata_json TEXT NOT NULL DEFAULT '{}'
                )
            """)
            db.execute("CREATE INDEX IF NOT EXISTS idx_candidates_sha ON image_candidates(sha256)")
            db.execute("CREATE INDEX IF NOT EXISTS idx_candidates_phash ON image_candidates(perceptual_hash)")

    def add(self, candidate: dict) -> dict:
        with self._connect() as db:
            db.execute("""
                INSERT INTO image_candidates (
                    id, original_filename, stored_filename, sha256, perceptual_hash,
                    width, height, source, source_url, rights_status, rights_note,
                    suggested_product_id, status, created_at, metadata_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?)
            """, (
                candidate["id"], candidate["original_filename"], candidate["stored_filename"],
                candidate["sha256"], candidate["perceptual_hash"], candidate["width"],
                candidate["height"], candidate.get("source"), candidate.get("source_url"),
                candidate.get("rights_status", "unknown"), candidate.get("rights_note"),
                candidate.get("suggested_product_id"), datetime.now(timezone.utc).isoformat(),
                json.dumps(candidate.get("metadata", {})),
            ))
        return self.get(candidate["id"])

    @staticmethod
    def _deserialize(row: sqlite3.Row) -> dict:
        item = dict(row)
        item["metadata"] = json.loads(item.pop("metadata_json") or "{}")
        return item

    def get(self, candidate_id: str) -> dict | None:
        with self._connect() as db:
            row = db.execute("SELECT * FROM image_candidates WHERE id = ?", (candidate_id,)).fetchone()
        return self._deserialize(row) if row else None

    def list(self, status: str | None = None, limit: int = 100) -> list[dict]:
        with self._connect() as db:
            if status:
                rows = db.execute("SELECT * FROM image_candidates WHERE status = ? ORDER BY created_at DESC LIMIT ?", (status, limit)).fetchall()
            else:
                rows = db.execute("SELECT * FROM image_candidates ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
        return [self._deserialize(row) for row in rows]

    def update_status(self, candidate_id: str, status: str, rights_status: str | None = None, rights_note: str | None = None, suggested_product_id: str | None = None) -> dict | None:
        with self._connect() as db:
            db.execute("""
                UPDATE image_candidates
                SET status = ?, rights_status = COALESCE(?, rights_status),
                    rights_note = COALESCE(?, rights_note),
                    suggested_product_id = COALESCE(?, suggested_product_id)
                WHERE id = ?
            """, (status, rights_status, rights_note, suggested_product_id, candidate_id))
        return self.get(candidate_id)
