from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile
import unittest

from fastapi.testclient import TestClient
from app import create_app
from evaluate import evaluate


class IntakeTest(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.client = TestClient(create_app(Path(work.name)))
        self.addCleanup(self.client.close)
        self.order = dict(site="East Yard", reference="EY-93", message="8 pcs 12mm tmt",
                          selections=["T12"])

    def submit(self, **changes):
        return self.client.post("/reservations", json={**self.order, **changes})

    def preview(self, message):
        return self.client.post("/preview", json={"message": message}).json()

    def left(self):
        return self.preview("8 pcs 12mm tmt")["products"]["T12"]["available"]

    def test_ambiguous_message(self):
        line = self.preview("2 bags cement")["lines"][0]
        self.assertIsNone(line["suggested"])
        self.assertIn("C43", line["options"])

    def test_wrong_specification(self):
        for sku in ["T08", "P20", "C43"]:
            self.assertEqual(self.submit(selections=[sku]).status_code, 422)
        self.assertEqual(self.left(), 45)

    def test_unknown_items(self):
        for text in ["4 pcs 12mm screws", "4 kg copper wire", "4 pcs 12 cm tmt", "4 bags white cement"]:
            self.assertFalse(self.preview(text)["lines"][0]["options"])

    def test_all_review_cases(self):
        self.assertEqual(evaluate("char_wb")["unsafe_suggestions"], [])

    def test_combined_stock_limit(self):
        self.assertEqual(self.submit(message="30 pcs TMT 12mm\n16 pcs 12mm rod",
                                     selections=["T12", "T12"]).status_code, 409)
        self.assertEqual(self.left(), 45)

    def test_rollback(self):
        self.assertEqual(self.submit(message="20 pcs TMT 12mm\n99 bags opc 43",
                                     selections=["T12", "C43"]).status_code, 409)
        self.assertEqual(self.left(), 45)

    def test_repeated_reference(self):
        self.assertFalse(self.submit().json()["duplicate"])
        self.assertTrue(self.submit().json()["duplicate"])
        self.assertEqual(self.submit(site="Lake View").status_code, 409)
        self.assertEqual(self.left(), 37)

    def test_competing_sites(self):
        def order(ref):
            return self.submit(reference=ref, message="30 pcs 12mm tmt").status_code
        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sorted(pool.map(order, ["EY-93", "EY-94"])), [200, 409])
        self.assertEqual(self.left(), 15)

    def test_release_and_export(self):
        self.submit()
        self.assertIn("EY-93,East Yard,T12,8,piece", self.client.get("/export/EY-93").text)
        url = "/reservations/EY-93/release"
        self.assertTrue(self.client.post(url).json()["restored"])
        self.assertFalse(self.client.post(url).json()["restored"])
        self.assertEqual(self.left(), 45)
        self.assertEqual(self.client.get("/export/EY-93").status_code, 404)
        self.assertEqual(self.submit().status_code, 409)

    def test_malformed_reference(self):
        self.assertEqual(self.submit(reference="=BAD").status_code, 422)
