import tempfile
import unittest
from pathlib import Path

import pyarrow as pa
from pyarrow import parquet

from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.adapters.dataset_sheet import Lot, read_sheet
from backend.http.datasets import routes


class DatasetSheetTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "data_train.parquet"

    def write(self, **columns):
        parquet.write_table(pa.table(columns), self.path)

    def test_sheet_preserves_order_ids_values_and_missing_cells(self):
        self.write(
            recipe_id=["003", "003", "001"],
            lot_id=["lot-a", "lot-b", "lot-c"],
            mv=pa.array([0.125, None, 0.5], type=pa.float64()),
            cv=["001", "", "003"],
        )

        sheet = read_sheet(self.path)

        self.assertEqual(sheet.filename, "data_train.parquet")
        self.assertEqual(sheet.recipe_count, 2)
        self.assertEqual(sheet.lots, [Lot("003", "lot-a"), Lot("003", "lot-b"), Lot("001", "lot-c")])
        self.assertEqual(sheet.rows, [["mv", "0.125", None, "0.5"], ["cv", "001", "", "003"]])

    def test_missing_or_invalid_keys_are_rejected(self):
        for columns in [{"recipe_id": ["001"]}, {"recipe_id": [None], "lot_id": ["lot"]}]:
            with self.subTest(columns=columns):
                self.write(**columns)
                with self.assertRaises(ValueError):
                    read_sheet(self.path)


    def test_catalog_and_exact_recipe_read_preserve_order_and_source_split(self):
        self.write(
            recipe_id=["test-like", "a/b + c", "a/b + c", "other"],
            lot_id=["lot-1", "lot-4", "lot-2", "lot-1"],
            mv=["A", "007", None, "D"],
            cv=[1.0, 2.0, 3.0, 4.0],
        )
        parquet.write_table(
            pa.table({"recipe_id": ["held-out"], "lot_id": ["lot-1"], "mv": [3.0]}),
            self.path.with_name("data_test.parquet"),
        )
        app = FastAPI()
        app.include_router(routes(self.path.parent))
        with TestClient(app) as client:
            train = client.get("/api/datasets/train/catalog")
            self.assertEqual(train.status_code, 200, train.text)
            self.assertEqual(train.json(), {
                "parameters": ["mv", "cv"], "recipes": ["a/b + c", "other", "test-like"],
            })
            test = client.get("/api/datasets/test/catalog")
            self.assertEqual(test.json(), {"parameters": ["mv"], "recipes": ["held-out"]})

            sheet = client.get("/api/datasets/train", params={"recipe_id": "a/b + c"})
            self.assertEqual(sheet.status_code, 200, sheet.text)
            self.assertEqual([lot["lot_id"] for lot in sheet.json()["lots"]], ["lot-4", "lot-2"])
            self.assertEqual(sheet.json()["rows"], [["mv", "007", None], ["cv", "2.0", "3.0"]])
            self.assertEqual(client.get("/api/datasets/test", params={"recipe_id": "a/b + c"}).status_code, 404)
            self.assertEqual(client.get("/api/datasets/train", params={"recipe_id": "a/b"}).status_code, 404)
            self.assertEqual(len(client.get("/api/datasets/train").json()["lots"]), 4)
