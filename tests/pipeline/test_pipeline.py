import unittest
from unittest.mock import Mock

from pipelines.pipeline import Failed, Pipeline


class PipelineTests(unittest.TestCase):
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
