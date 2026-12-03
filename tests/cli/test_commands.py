import csv
import io
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class CommandTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.workdir = Path(directory.name)
        src = Path(__file__).resolve().parents[2] / "src"
        self.env = {**os.environ, "PYTHONPATH": os.pathsep.join(
            filter(None, (str(src), os.environ.get("PYTHONPATH")))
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
