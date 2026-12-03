import tempfile
import unittest
from pathlib import Path

import pyarrow as pa
from pyarrow import parquet

from backend.adapters.dataset_sheet import Lot, read_sheet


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
