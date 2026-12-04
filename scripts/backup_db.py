"""Create a consistent SQLite backup; the source database is never modified."""

from datetime import datetime
from pathlib import Path
import sqlite3
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from server import DB_PATH  # noqa: E402


if __name__ == "__main__":
    if not DB_PATH.exists():
        print(f"Database does not exist yet: {DB_PATH}")
        print("Create it with: python scripts/init_db.py")
        raise SystemExit(1)

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    destination = DB_PATH.with_name(f"{DB_PATH.stem}-backup-{stamp}{DB_PATH.suffix}")
    with sqlite3.connect(DB_PATH) as source, sqlite3.connect(destination) as target:
        source.backup(target)
    print(f"Backup created: {destination}")
