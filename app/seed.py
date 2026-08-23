"""python -m app.seed

After editing catalog/junia.json, run this to insert NEW parties/skus/aliases.
Existing rows and learned aliases are never overwritten (INSERT OR IGNORE).
"""
from app.db import get_conn
from app.migrations import CATALOG_PATH, run

if __name__ == "__main__":
    run(get_conn())
    print(f"seeded from {CATALOG_PATH} (new rows only; learned aliases untouched)")
