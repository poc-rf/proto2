import tempfile
import unittest
from pathlib import Path

import pyarrow as pa
from pyarrow import parquet

from proto2.pipeline import Completed, Failed
from proto2.steps.dataset_split import DatasetSplitRequest, dataset_split


class DatasetSplitTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        self.source = root / "source.parquet"
        self.output = root / "processed"
        self.request = DatasetSplitRequest(self.source, self.output, test_fraction=0.25, seed=17)
        self.rows = [
            {"recipe_id": f"recipe_{recipe}", "lot_id": f"{recipe}_{lot}", "mv": 0.3, "cv": 0.5}
            for lot in range(3)
            for recipe in range(8)
        ]

    def write(self, rows):
        parquet.write_table(pa.Table.from_pylist(rows), self.source)

    def test_preserves_all_rows_with_disjoint_recipe_groups(self):
        self.write(self.rows)
        result = dataset_split.run(self.request)
        self.assertIsInstance(result, Completed)
        train = parquet.read_table(self.output / "data_train.parquet")
        test = parquet.read_table(self.output / "data_test.parquet")

        train_ids = set(train["recipe_id"].to_pylist())
        test_ids = set(test["recipe_id"].to_pylist())
        self.assertEqual(len(train_ids), 6)
        self.assertEqual(len(test_ids), 2)
        self.assertFalse(train_ids & test_ids)
        self.assertCountEqual(train.to_pylist() + test.to_pylist(), self.rows)

        self.write(list(reversed(self.rows)))
        self.assertIsInstance(dataset_split.run(self.request), Completed)
        self.assertEqual(set(parquet.read_table(self.output / "data_test.parquet")["recipe_id"].to_pylist()), test_ids)

    def test_one_recipe_fails_without_replacing_existing_outputs(self):
        self.write(self.rows)
        self.assertIsInstance(dataset_split.run(self.request), Completed)
        paths = [self.output / "data_train.parquet", self.output / "data_test.parquet"]
        before = [path.read_bytes() for path in paths]

        self.write(self.rows[:1])
        result = dataset_split.run(self.request)

        self.assertIsInstance(result, Failed)
        self.assertIn("at least two distinct recipe IDs", str(result.error))
        self.assertEqual([path.read_bytes() for path in paths], before)

    def test_invalid_fraction_creates_no_output(self):
        request = DatasetSplitRequest(self.source, self.output, test_fraction=1)
        result = dataset_split.run(request)
        self.assertIsInstance(result, Failed)
        self.assertEqual(result.step, "validate_request")
        self.assertFalse(self.output.exists())
