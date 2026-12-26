"""Verify that a database file contains every required table."""
import sqlite3
import sys
from pathlib import Path

REQUIRED_TABLES = {"items"}

path = Path(sys.argv[1])
if not path.is_file():
    print(f"SCHEMA MISSING: no database at {path}")
    sys.exit(1)
conn = sqlite3.connect(path)
try:
    tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
finally:
    conn.close()
missing = REQUIRED_TABLES - tables
if missing:
    print(f"SCHEMA MISSING: {sorted(missing)}")
    sys.exit(1)
print("SCHEMA OK: items")
