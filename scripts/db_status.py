"""Show the configured database path and stored DockResolve record counts."""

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

    with sqlite3.connect(DB_PATH) as conn:
        tables = {row[0] for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
        )}
        print(f"Database: {DB_PATH}")
        print(f"Size: {DB_PATH.stat().st_size:,} bytes")
        for table in ("drafts", "cases", "audit_events"):
            if table in tables:
                count = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                print(f"{table}: {count}")
            else:
                print(f"{table}: table missing (run python scripts/init_db.py)")
