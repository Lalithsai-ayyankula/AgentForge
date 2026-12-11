import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from app import app
from fastapi.testclient import TestClient


class RegressionTests(unittest.TestCase):
    def test_health_contract(self):
        self.assertEqual(TestClient(app).get("/health").json(), {"ok": True})


    def test_existing_happy_path(self):
        client = TestClient(app)
        response = client.request(method='GET', url='/quote?quantity=2')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {'quantity': 2, 'total': 6})
