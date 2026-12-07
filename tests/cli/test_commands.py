import csv
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from pyarrow import parquet


class CommandTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.workdir = Path(directory.name)
        project_root = Path(__file__).resolve().parents[2]
        self.env = {**os.environ, "PYTHONPATH": os.pathsep.join(
            filter(None, (str(project_root), os.environ.get("PYTHONPATH")))
        )}

    def run_cli(self, *args):
        return subprocess.run(
            [sys.executable, "-m", "pipelines.cli", *args],
            cwd=self.workdir,
            env=self.env,
            capture_output=True,
            text=True,
        )

    def test_data_generation_writes_csv(self):
        generated = self.run_cli(
            "data_generation", "--recipes", "2", "--lots-per-recipe", "3", "--seed", "7"
        )
        self.assertEqual(generated.returncode, 0, generated.stderr)
        self.assertEqual(generated.stdout, "")
        output = self.workdir / "data/raw/generated.csv"
        with output.open(newline="") as stream:
            header, *lots = csv.reader(stream)
        self.assertEqual(header[:2], ["recipe_id", "lot_id"])
        self.assertEqual(len(header), 2002)
        self.assertEqual(len(lots), 6)
        self.assertEqual({lot[0] for lot in lots}, {"generated_recipe_0001", "generated_recipe_0002"})

    def test_default_pipeline_uses_catalog_and_keeps_each_recipe_together(self):
        catalog_path = Path(__file__).resolve().parents[2] / "docs/display-photolithography-parameters.json"
        catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
        mv_columns = [name for family in catalog["families"] for name in family["field_ids"]]

        result = self.run_cli("data_generation")
        self.assertEqual(result.returncode, 0, result.stderr)
        raw = self.workdir / "data/raw/generated.csv"
        with raw.open(encoding="utf-8", newline="") as stream:
            header = next(csv.reader(stream))
        self.assertEqual(len(mv_columns), 2000)
        self.assertEqual(header, ["recipe_id", "lot_id", *mv_columns])

        for args in (("data_serialization", "data/raw"), ("data_synthesis",), ("data_split",)):
            result = self.run_cli(*args)
            self.assertEqual(result.returncode, 0, result.stderr)

        processed = self.workdir / "data/processed"
        train = parquet.read_table(processed / "data_train.parquet")
        test = parquet.read_table(processed / "data_test.parquet")
        self.assertEqual(train.column_names, [*header, "cd_nm"])
        self.assertEqual(test.schema, train.schema)
        self.assertTrue(all(20 <= cd <= 60 for table in (train, test) for cd in table["cd_nm"].to_pylist()))
        self.assertEqual((train.num_rows, test.num_rows), (32, 8))
        self.assertTrue(set(train["recipe_id"].to_pylist()).isdisjoint(test["recipe_id"].to_pylist()))

    def test_output_dash_still_writes_csv_to_stdout(self):
        result = self.run_cli("data_generation", "--recipes", "1", "--output", "-")

        self.assertEqual(result.returncode, 0, result.stderr)
        _, *lots = csv.reader(io.StringIO(result.stdout))
        self.assertEqual(len(lots), 4)
        self.assertEqual({lot[0] for lot in lots}, {"recipe_0001"})
        self.assertFalse((self.workdir / "data").exists())

    def test_pipeline_failure_writes_only_stderr(self):
        result = self.run_cli("data_generation", "--recipes", "0")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertEqual(result.stderr.strip(), "validate_request: recipes must be positive")
        self.assertFalse((self.workdir / "data").exists())

    def test_unknown_arguments_report_usage_error(self):
        result = self.run_cli("data_generation", "--unknown")
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")
        self.assertIn("unrecognized arguments", result.stderr)
