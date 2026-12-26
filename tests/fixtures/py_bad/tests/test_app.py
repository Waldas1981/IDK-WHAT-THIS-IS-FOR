import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from app import greet  # noqa: E402


class GreetTests(unittest.TestCase):
    def test_greet_has_exclamation(self):
        # Deliberate defect: the specification says greet() should end with "!".
        self.assertEqual(greet("ada"), "hello, ada!")


if __name__ == "__main__":
    unittest.main()
