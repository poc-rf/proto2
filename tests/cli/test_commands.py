import csv
import io
import json
import subprocess
import sys
import unittest


class CommandTests(unittest.TestCase):
    def run_cli(self, *args, stdin=""):
        return subprocess.run(
            [sys.executable, "-m", "proto2.cli", *args],
            input=stdin,
            capture_output=True,
            text=True,
        )

    def test_commands_read_their_input_and_write_their_output(self):
        summary = self.run_cli("text-summary", "Blue blue green")
        self.assertEqual(summary.returncode, 0, summary.stderr)
        self.assertEqual(json.loads(summary.stdout), {"unique_words": 2, "words": 3})

        inventory = self.run_cli("inventory-totals", "-", stdin="sku,quantity\nA,2\nA,4\n")
        self.assertEqual(inventory.returncode, 0, inventory.stderr)
        self.assertEqual(json.loads(inventory.stdout), {"A": 6})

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
        for args, error in [
            (("text-summary", " "), "require_words: text must contain at least one word"),
            (("inventory-totals", "invalid"), "validate_rows: expected CSV header: sku,quantity"),
            (("data_generation", "--recipes", "0"), "validate_request: recipes must be positive"),
        ]:
            with self.subTest(command=args[0]):
                result = self.run_cli(*args)
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stdout, "")
                self.assertEqual(result.stderr.strip(), error)

    def test_pipeline_arguments_are_scoped_to_the_command(self):
        result = self.run_cli("text-summary", "--recipes", "2", "blue")
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")
        self.assertIn("unrecognized arguments", result.stderr)
