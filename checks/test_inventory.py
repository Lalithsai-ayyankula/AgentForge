import sys
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

source = Path("/src")
if not source.is_dir():
    source = Path(__file__).resolve().parents[1] / "demo-repository"
sys.path.insert(0, str(source))
from inventory import app  # noqa: E402


class InventoryTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def test_first_page(self):
        self.assertEqual(self.client.get("/items").json(),
                         {"items": ["keyboard", "monitor"], "total": 4})

    def test_second_page(self):
        self.assertEqual(self.client.get("/items?offset=2").json(),
                         {"items": ["mouse", "webcam"], "total": 4})

    def test_offset_past_end(self):
        self.assertEqual(self.client.get("/items?offset=10").json(),
                         {"items": [], "total": 4})


if __name__ == "__main__":
    unittest.main(verbosity=2)

