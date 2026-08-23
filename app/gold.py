"""Gold — the moat. Every HAAN writes one (utterance -> confirmed sauda)
pair. Voided drafts never do. These lines train Bol-munim; they never
leave for a vendor, and no balance/khata field ever lands in them.
"""
from __future__ import annotations

import json
from pathlib import Path

from app import db

ROOT = Path(__file__).resolve().parent.parent
GOLD_DIR = ROOT / "data" / "gold"
GOLD_PATH = GOLD_DIR / "gold.jsonl"


def count() -> int:
    return db.get_conn().execute("SELECT COUNT(*) FROM gold_pairs").fetchone()[0]


def export_jsonl(path: Path | None = None) -> tuple[Path, int]:
    """Write every gold pair as JSONL: raw_text + the confirmed sauda.
    Returns (path, rows)."""
    path = path or GOLD_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = db.get_conn().execute(
        "SELECT id, ts, kind, raw_text, sauda_json, extractor,"
        " shop_state_code, audio_file FROM gold_pairs ORDER BY id"
    ).fetchall()
    with path.open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps({
                "id": r["id"],
                "ts": r["ts"],
                "kind": r["kind"],
                "raw_text": r["raw_text"],
                "sauda": json.loads(r["sauda_json"]),
                "extractor": r["extractor"],
                "shop_state_code": r["shop_state_code"],
                "audio_file": r["audio_file"],
            }, ensure_ascii=False) + "\n")
    return path, len(rows)
