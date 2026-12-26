import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import migrate  # noqa: E402


class ItemsTableTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db_path = Path(self.tmp.name) / "test.db"
        migrate.apply(self.db_path)
        self.conn = sqlite3.connect(self.db_path)
        self.addCleanup(self.conn.close)

    def test_insert_and_read_back(self):
        self.conn.execute("INSERT INTO items (name) VALUES (?)", ("gear",))
        self.assertEqual(self.conn.execute("SELECT name FROM items").fetchall(), [("gear",)])

    def test_name_is_unique(self):
        self.conn.execute("INSERT INTO items (name) VALUES ('gear')")
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute("INSERT INTO items (name) VALUES ('gear')")

    def test_name_is_required(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute("INSERT INTO items (name) VALUES (NULL)")

    def test_migrate_refuses_to_overwrite(self):
        with self.assertRaises(SystemExit):
            migrate.apply(self.db_path)


if __name__ == "__main__":
    unittest.main()
