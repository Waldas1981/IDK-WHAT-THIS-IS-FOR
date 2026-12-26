"""Apply every migrations/*.sql file, in order, to a NEW database file."""
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def apply(db_path):
    db = Path(db_path)
    if db.exists():
        raise SystemExit(f"refusing to overwrite existing database {db}")
    db.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db)
    try:
        for script in sorted((ROOT / "migrations").glob("*.sql")):
            conn.executescript(script.read_text(encoding="utf-8"))
        conn.commit()
    finally:
        conn.close()


if __name__ == "__main__":
    apply(sys.argv[1])
    print(f"MIGRATED {sys.argv[1]}")
