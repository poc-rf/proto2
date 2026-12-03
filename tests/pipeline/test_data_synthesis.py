import tempfile
import unittest
from pathlib import Path

import pyarrow as pa
from pyarrow import parquet

from pipelines.pipeline import Completed, Failed
from pipelines.steps.data_synthesis import CvSynthesisRequest, CvSynthesisResult, data_synthesis


class DataSynthesisTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.source = Path(directory.name) / "mv.parquet"
        self.output = Path(directory.name) / "processed/data_synthesis.parquet"
        self.lot = {
            "recipe_id": "recipe_a",
            "lot_id": "lot_01",
            "mv_expose_dose_01": 0.4,
            "mv_expose_focus_offset_01": 0.6,
            "mv_align_stage_x_offset_01": 0.3,
            "mv_align_stage_y_offset_01": 0.7,
            "mv_coat_resist_flow_01": 0.4,
            "mv_coat_slit_gap_01": 0.6,
            "mv_clean_spray_pressure_01": 0.8,
            "tool_id": "tool-01",
        }

    def run_synthesis(self, rows):
        parquet.write_table(pa.Table.from_pylist(rows), self.source)
        return data_synthesis.run(CvSynthesisRequest(self.source, self.output))

    def test_preserves_input_and_appends_cv_responses(self):
        self.assertEqual(self.run_synthesis([self.lot]), Completed(CvSynthesisResult(self.output, 1)))
        source = parquet.read_table(self.source)
        output = parquet.read_table(self.output)
        self.assertEqual(output.column_names, [
            *source.column_names, "cv_linewidth", "cv_overlay_error", "cv_resist_thickness",
        ])
        self.assertTrue(output.select(source.column_names).equals(source, check_metadata=True))
        before, = output.to_pylist()

        self.run_synthesis([self.lot])
        self.assertEqual(parquet.read_table(self.output).to_pylist(), [before])

        self.run_synthesis([{**self.lot, "mv_expose_dose_01": 0.6}])
        after, = parquet.read_table(self.output).to_pylist()
        self.assertAlmostEqual(after["cv_linewidth"] - before["cv_linewidth"], 0.14)
        self.assertEqual(after["cv_overlay_error"], before["cv_overlay_error"])
        self.assertEqual(after["cv_resist_thickness"], before["cv_resist_thickness"])

    def test_duplicate_lot_is_rejected_and_existing_cv_is_preserved(self):
        self.assertIsInstance(self.run_synthesis([self.lot]), Completed)
        before = self.output.read_bytes()

        result = self.run_synthesis([self.lot, self.lot])

        self.assertIsInstance(result, Failed)
        self.assertIn("duplicate recipe_id/lot_id", str(result.error))
        self.assertEqual(self.output.read_bytes(), before)

    def test_existing_cv_columns_are_rejected(self):
        result = self.run_synthesis([{**self.lot, "cv_linewidth": 0.9}])

        self.assertIsInstance(result, Failed)
        self.assertIn("cv_linewidth", str(result.error))
        self.assertFalse(self.output.exists())

    def test_missing_mv_family_is_rejected(self):
        self.lot.pop("mv_expose_dose_01")

        result = self.run_synthesis([self.lot])

        self.assertIsInstance(result, Failed)
        self.assertIn("mv_expose_dose_", str(result.error))
        self.assertFalse(self.output.exists())
