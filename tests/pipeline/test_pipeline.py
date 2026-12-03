import unittest
from unittest.mock import Mock

from proto2.pipeline import Completed, Failed, Pipeline
from proto2.steps.inventory import inventory_totals
from proto2.steps.text_summary import text_summary


class PipelineTests(unittest.TestCase):
    def test_text_summary(self):
        self.assertEqual(
            text_summary.run("Blue blue green"),
            Completed({"words": 3, "unique_words": 2}),
        )

    def test_inventory_totals(self):
        source = 'sku,quantity\n"A,1",2\nB,3\n"A,1",4\n'
        self.assertEqual(inventory_totals.run(source), Completed({"A,1": 6, "B": 3}))

    def test_text_summary_reports_middle_step_failure(self):
        result = text_summary.run("  \n ")

        self.assertIsInstance(result, Failed)
        self.assertEqual(result.step, "require_words")
        self.assertEqual(str(result.error), "text must contain at least one word")

    def test_inventory_reports_middle_step_failure(self):
        result = inventory_totals.run("sku,quantity\nA,2\nB,-1\n")

        self.assertIsInstance(result, Failed)
        self.assertEqual(result.step, "validate_rows")
        self.assertEqual(str(result.error), "record 3 quantity must be non-negative")

    def test_first_failure_preserves_cause_and_skips_all_later_steps(self):
        cause = RuntimeError("middle stage failed")
        first = Mock(return_value=42)
        middle = Mock(side_effect=cause)
        later = Mock()
        last = Mock()
        pipeline = (
            Pipeline.start("first", first)
            .then("middle", middle)
            .then("later", later)
            .then("last", last)
        )

        self.assertEqual(pipeline.run("input"), Failed("middle", cause))
        first.assert_called_once_with("input")
        middle.assert_called_once_with(42)
        later.assert_not_called()
        last.assert_not_called()


if __name__ == "__main__":
    unittest.main()
