import csv
import io
import subprocess
import sys
import unittest


class CommandTests(unittest.TestCase):
    def run_cli(self, *args):
        return subprocess.run(
            [sys.executable, "-m", "proto2.cli", *args],
            capture_output=True,
            text=True,
        )

    def test_data_generation_writes_csv(self):
        generated = self.run_cli(
            "data_generation", "--recipes", "2", "--lots-per-recipe", "3", "--seed", "7"
        )
        self.assertEqual(generated.returncode, 0, generated.stderr)
        header, *lots = csv.reader(io.StringIO(generated.stdout))
        self.assertEqual(header[:2], ["recipe_id", "lot_id"])
        self.assertEqual(len(header), 2002)
        self.assertEqual(len(lots), 6)
        self.assertEqual(len({lot[0] for lot in lots}), 2)

    def test_pipeline_failure_writes_only_stderr(self):
        result = self.run_cli("data_generation", "--recipes", "0")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertEqual(result.stderr.strip(), "validate_request: recipes must be positive")

    def test_unknown_arguments_report_usage_error(self):
        result = self.run_cli("data_generation", "--unknown")
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")
        self.assertIn("unrecognized arguments", result.stderr)
