import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "service"))

from api_service import ITEMS, validate_item  # noqa: E402


class ValidateItemTests(unittest.TestCase):
    def setUp(self):
        ITEMS.clear()

    def test_rejects_missing_name(self):
        self.assertEqual(validate_item({})[0], 400)

    def test_rejects_non_string_name(self):
        self.assertEqual(validate_item({"name": 5})[0], 400)

    def test_accepts_and_trims_name(self):
        code, payload = validate_item({"name": "  gear "})
        self.assertEqual(code, 201)
        self.assertEqual(payload["name"], "gear")


if __name__ == "__main__":
    unittest.main()
