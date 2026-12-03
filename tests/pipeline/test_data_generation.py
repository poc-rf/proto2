import csv
from io import StringIO
import unittest

from pipelines.pipeline import Completed, Failed
from pipelines.steps.data_generation import GenerationRequest, data_generation


class DataGenerationTests(unittest.TestCase):
    def generate(self, seed=42):
        output = StringIO()
        self.assertEqual(data_generation.run(GenerationRequest(output, recipes=2, seed=seed)), Completed(8))
        return output.getvalue()

    def test_csv_contains_only_identifiers_and_2000_unique_mvs(self):
        header, *rows = list(csv.reader(StringIO(self.generate())))

        self.assertEqual(header[:2], ["recipe_id", "lot_id"])
        self.assertEqual(len(header), 2002)
        self.assertEqual(len(set(header)), len(header))
        self.assertTrue(all(name.startswith("mv_") for name in header[2:]))
        self.assertEqual(len(rows), 8)
        self.assertEqual(len({row[1] for row in rows}), 8)
        for row in rows:
            self.assertEqual(len(row), len(header))
            self.assertTrue(all(0 <= float(value) <= 1 for value in row[2:]))

    def test_lots_use_cumulative_adjustments_with_smaller_steps(self):
        _, *rows = list(csv.reader(StringIO(self.generate())))
        for recipe_number in (1, 2):
            recipe_id = f"recipe_{recipe_number:04d}"
            lots = [row for row in rows if row[0] == recipe_id]
            self.assertEqual(
                [row[1] for row in lots],
                [f"{recipe_id}_lot_{lot:04d}" for lot in range(1, 5)],
            )
            previous_changes = None
            for before, after in zip(lots, lots[1:]):
                changes = {
                    index: float(new) - float(old)
                    for index, (old, new) in enumerate(zip(before[2:], after[2:]))
                    if old != new
                }
                self.assertGreater(len(changes), 0)
                self.assertLess(len(changes), 2000)
                if previous_changes is not None:
                    self.assertEqual(set(changes), set(previous_changes))
                    for index, change in changes.items():
                        self.assertAlmostEqual(change * 2, previous_changes[index], delta=0.000003)
                previous_changes = changes

    def test_recipes_share_baseline_settings(self):
        _, *rows = list(csv.reader(StringIO(self.generate())))
        first_final, second_final = rows[3], rows[7]
        common = sum(first == second for first, second in zip(first_final[2:], second_final[2:], strict=True))
        self.assertGreaterEqual(common, 1800)
        self.assertLess(common, 2000)

    def test_seed_reproduces_history(self):
        self.assertEqual(self.generate(), self.generate())
        self.assertNotEqual(self.generate(), self.generate(seed=43))

    def test_invalid_counts_emit_no_csv(self):
        for recipes, lots in [(0, 4), (2, 0)]:
            with self.subTest(recipes=recipes, lots=lots):
                output = StringIO()
                result = data_generation.run(GenerationRequest(output, recipes, lots))
                self.assertIsInstance(result, Failed)
                self.assertEqual(result.step, "validate_request")
                self.assertEqual(output.getvalue(), "")
