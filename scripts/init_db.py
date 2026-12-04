"""Create or update the local DockResolve SQLite schema without deleting data."""

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from server import DB_PATH, setup_db  # noqa: E402


if __name__ == "__main__":
    setup_db()
    print(f"DockResolve database is ready: {DB_PATH}")
