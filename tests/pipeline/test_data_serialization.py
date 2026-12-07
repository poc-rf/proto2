import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from pyarrow import parquet

from pipelines.pipeline import Completed, Failed
from pipelines.steps.data_serialization import SerializedData, SerializationRequest, data_serialization


class DataSerializationTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.workdir = Path(directory.name)
        self.raw = self.workdir / "data/raw"
        self.raw.mkdir(parents=True)
        self.output = self.raw / "custom.parquet"

    def csv_file(self, relative_path, content):
        path = self.raw / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def test_cli_creates_the_default_processed_output(self):
        self.csv_file("lot.csv", "recipe_id,mv_pressure\n001,25\n")
        project_root = Path(__file__).resolve().parents[2]
        env = {**os.environ, "PYTHONPATH": os.pathsep.join(
            filter(None, (str(project_root), os.environ.get("PYTHONPATH")))
        )}
        result = subprocess.run(
            [sys.executable, "-m", "pipelines.cli", "data_serialization", "data/raw"],
            cwd=self.workdir,
            env=env,
            capture_output=True,
            text=True,
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        output = self.workdir / "data/processed/data_serialized.parquet"
        self.assertEqual(parquet.read_table(output).to_pylist(), [
            {"recipe_id": "001", "mv_pressure": 25},
        ])
        self.assertFalse((self.workdir / "data/processed/data.parquet").exists())

    def test_combines_nested_csvs_without_filename_rules(self):
        self.csv_file("a zone/arbitrary.CSV", "recipe_id,lot_id,mv_pressure\n001,010,25\n")
        self.csv_file("다른 층/2025/again/whatever.csv", "mv_pressure,lot_id,recipe_id\n27.5,011,002\n")
        self.csv_file("unrelated.txt", "not a CSV")
        request = SerializationRequest(self.raw, self.output)

        self.assertEqual(data_serialization.run(request), Completed(SerializedData(self.output, 2, 2)))
        self.assertEqual(data_serialization.run(request), Completed(SerializedData(self.output, 2, 2)))
        self.assertEqual(parquet.read_table(self.output).to_pylist(), [
            {"recipe_id": "001", "lot_id": "010", "mv_pressure": 25.0},
            {"recipe_id": "002", "lot_id": "011", "mv_pressure": 27.5},
        ])

    def test_schema_mismatch_preserves_existing_parquet(self):
        self.csv_file("ok.csv", "recipe_id,mv_pressure\n001,25\n")
        request = SerializationRequest(self.raw, self.output)
        self.assertIsInstance(data_serialization.run(request), Completed)
        before = self.output.read_bytes()
        bad_file = self.csv_file("z/bad.csv", "recipe_id,mv_speed\n001,50\n")

        result = data_serialization.run(request)

        self.assertIsInstance(result, Failed)
        self.assertEqual(result.step, "write_parquet")
        self.assertIn(str(bad_file), str(result.error))
        self.assertEqual(self.output.read_bytes(), before)

    def test_no_csv_is_an_error_and_does_not_create_output(self):
        result = data_serialization.run(SerializationRequest(self.raw, self.output))

        self.assertIsInstance(result, Failed)
        self.assertEqual(result.step, "discover_csvs")
        self.assertFalse(self.output.exists())
