"""Export gold pairs from CLI:  python -m scripts.export_gold

Writes data/gold/gold.jsonl — the (utterance -> confirmed sauda) pairs that
train Bol-munim. Keep them local; do not upload to any vendor API.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import db, gold                     # noqa: E402
from app.migrations import run as migrate    # noqa: E402


def main() -> None:
    migrate(db.get_conn())
    path, rows = gold.export_jsonl()
    print(f"{rows} gold pairs -> {path}")
    print("ye lines Bol-munim ko train karengi — kisi vendor ko na dena.")


if __name__ == "__main__":
    main()
