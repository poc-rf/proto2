import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from os import link
from pathlib import Path
from threading import Barrier
from unittest.mock import patch

import pyarrow as pa
from pyarrow import parquet

from pipelines.pipeline import Completed, Failed
from pipelines.steps.data_split import DatasetSplitRequest, data_split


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
        result = data_split.run(self.request)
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
        next_output = self.output.with_name("next-version")
        self.assertIsInstance(data_split.run(replace(self.request, output_directory=next_output)), Completed)
        self.assertEqual(set(parquet.read_table(next_output / "data_test.parquet")["recipe_id"].to_pylist()), test_ids)
        self.assertEqual(
            {path.name for path in self.output.iterdir()}, {"data_train.parquet", "data_test.parquet"}
        )

    def test_existing_outputs_are_never_overwritten(self):
        self.write(self.rows)
        self.assertIsInstance(data_split.run(self.request), Completed)
        paths = [self.output / "data_train.parquet", self.output / "data_test.parquet"]
        before = [path.read_bytes() for path in paths]

        self.write([{**row, "cv": 0.8} for row in self.rows])
        result = data_split.run(self.request)

        self.assertIsInstance(result, Failed)
        self.assertIn("choose a new output directory", str(result.error))
        self.assertEqual([path.read_bytes() for path in paths], before)

    def test_two_writers_cannot_mix_train_and_test(self):
        self.write(self.rows)
        other_source = self.source.with_name("other.parquet")
        parquet.write_table(pa.Table.from_pylist([{**row, "cv": 0.8} for row in self.rows]), other_source)
        both_ready = Barrier(2)

        def link_after_both_writers_finish(source, target):
            if target.name == "data_train.parquet":
                both_ready.wait(timeout=5)
            link(source, target)

        with patch("pipelines.steps.data_split.link", side_effect=link_after_both_writers_finish):
            with ThreadPoolExecutor() as pool:
                requests = (self.request, replace(self.request, source=other_source))
                results = list(pool.map(data_split.run, requests))

        self.assertCountEqual([type(result) for result in results], [Completed, Failed])
        train = parquet.read_table(self.output / "data_train.parquet")
        test = parquet.read_table(self.output / "data_test.parquet")
        self.assertEqual(set(train["cv"].to_pylist()), set(test["cv"].to_pylist()))

    def test_one_recipe_cannot_create_a_split(self):
        self.write(self.rows[:1])
        result = data_split.run(self.request)
        self.assertIsInstance(result, Failed)
        self.assertIn("at least two distinct recipe IDs", str(result.error))
        self.assertFalse(self.output.exists())

    def test_invalid_fraction_creates_no_output(self):
        request = DatasetSplitRequest(self.source, self.output, test_fraction=1)
        result = data_split.run(request)
        self.assertIsInstance(result, Failed)
        self.assertEqual(result.step, "validate_request")
        self.assertFalse(self.output.exists())
