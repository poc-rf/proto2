import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pyarrow as pa
from pyarrow import parquet

from fastapi.testclient import TestClient

from backend.adapters.dataset_sheet import Lot, read_sheet
from backend.adapters.parquet import RecipeData
from backend.app import create_app
from backend.errors import WorkspaceError


class DatasetSheetTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "data_train.parquet"

    def write(self, **columns):
        parquet.write_table(pa.table(columns), self.path)

    def test_sheet_preserves_order_ids_values_and_missing_cells(self):
        self.write(
            recipe_id=["003", "003", "001"],
            lot_id=["lot-a", "lot-b", "lot-c"],
            mv=pa.array([0.125, None, 0.5], type=pa.float64()),
            cv=["001", "", "003"],
        )

        sheet = read_sheet(self.path)

        self.assertEqual(sheet.filename, "data_train.parquet")
        self.assertEqual(sheet.recipe_count, 2)
        self.assertEqual(sheet.lots, [Lot("003", "lot-a"), Lot("003", "lot-b"), Lot("001", "lot-c")])
        self.assertEqual(sheet.rows, [["mv", "0.125", None, "0.5"], ["cv", "001", "", "003"]])

    def test_missing_or_invalid_keys_are_rejected(self):
        for columns in [{"recipe_id": ["001"]}, {"recipe_id": [None], "lot_id": ["lot"]}]:
            with self.subTest(columns=columns):
                self.write(**columns)
                with self.assertRaises(ValueError):
                    read_sheet(self.path)


    def test_catalog_and_exact_recipe_read_preserve_order_and_source_split(self):
        self.write(
            recipe_id=["test-like", "a/b + c", "a/b + c", "other"],
            lot_id=["lot-1", "lot-4", "lot-2", "lot-1"],
            mv=["A", "007", None, "D"],
            cv=[1.0, 2.0, 3.0, 4.0],
        )
        parquet.write_table(
            pa.table({"recipe_id": ["held-out"], "lot_id": ["lot-1"], "mv": [3.0]}),
            self.path.with_name("data_test.parquet"),
        )
        app = create_app(self.path.parent, self.path.parent / "workspace.sqlite3")
        with TestClient(app) as client:
            train = client.get("/api/datasets/train/catalog")
            self.assertEqual(train.status_code, 200, train.text)
            self.assertEqual(train.json(), {
                "parameters": ["mv", "cv"], "recipes": ["a/b + c", "other", "test-like"],
            })
            test = client.get("/api/datasets/test/catalog")
            self.assertEqual(test.json(), {"parameters": ["mv"], "recipes": ["held-out"]})

            sheet = client.get("/api/datasets/train", params={"recipe_id": "a/b + c"})
            self.assertEqual(sheet.status_code, 200, sheet.text)
            self.assertEqual([lot["lot_id"] for lot in sheet.json()["lots"]], ["lot-4", "lot-2"])
            self.assertEqual(sheet.json()["rows"], [["mv", "007", None], ["cv", "2.0", "3.0"]])
            self.assertEqual(client.get("/api/datasets/test", params={"recipe_id": "a/b + c"}).status_code, 404)
            self.assertEqual(client.get("/api/datasets/train", params={"recipe_id": "a/b"}).status_code, 404)
            self.assertEqual(len(client.get("/api/datasets/train").json()["lots"]), 4)


class RecipeSnapshotTests(unittest.TestCase):
    def setUp(self):
        self.directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.reader = RecipeData(self.directory)

    def write(self, path, recipe):
        parquet.write_table(pa.table({"recipe_id": [recipe], "lot_id": ["lot1"], "cd_nm": [42.0]}), path)

    def test_legacy_dataset_pointer_keeps_partial_flat_updates_out_of_api(self):
        version = "a" * 32
        saved = self.directory / ".split-versions" / version
        saved.mkdir(parents=True)
        (self.directory / ".split-current").write_text(version + "\n")
        for split in ("train", "test"):
            path = self.reader.path(split)
            self.write(saved / path.name, split + "-old")
            self.write(path, split + ("-new" if split == "train" else "-old"))
        with TestClient(create_app(self.directory, self.directory / "workspace.sqlite3")) as client:
            listing = client.get("/api/scenarios")
            self.assertEqual(listing.status_code, 200, listing.text)
            for split in ("train", "test"):
                catalog = client.get(f"/api/datasets/{split}/catalog")
                self.assertEqual(catalog.json()["recipes"], [split + "-old"])

    def test_atomic_replacement_cannot_pair_old_rows_with_new_hash(self):
        path = self.reader.path("train")
        next_file = self.directory / "next.parquet"
        self.write(path, "old")
        self.write(next_file, "new")
        old_version = self.reader.version("train")
        self.write(self.reader.path("test"), "test")
        snapshot = RecipeData.snapshot(self.directory)
        original = parquet.read_table

        def read_then_replace(source, **kwargs):
            next_file.replace(path)
            return original(source, **kwargs)

        with patch.object(parquet, "read_table", read_then_replace):
            self.assertEqual(self.reader.recipe_refs("train"), [
                {"recipe_id": "old", "recipe_version": old_version},
            ])
        self.assertEqual(self.reader.recipe_refs("train")[0]["recipe_id"], "new")
        with self.assertRaises(WorkspaceError) as error:
            snapshot.targets("train")
        self.assertEqual(error.exception.code, "dataset_changed")

    def test_final_lot_rules_skip_cd_missing_on_the_latest_lot(self):
        parquet.write_table(pa.table({
            "recipe_id": ["incomplete", "incomplete", "complete", "complete"],
            "lot_id": ["lot2", "lot10", "lot2", "lot10"],
            "cd_nm": [41., None, 40., 42.],
        }), self.reader.path("train"))
        self.assertEqual([lot["lot_id"] for lot in self.reader.history("train", "incomplete")], ["lot2", "lot10"])
        ranked = self.reader.targets("train")
        self.assertEqual([(item["recipe_id"], item["lot_id"], item["value"]) for item in ranked],
                         [("complete", "lot10", 42.)])
        final = self.reader.final_lots("train", ["complete", "incomplete"], ["cd_nm"])
        self.assertEqual(final["complete"]["lot_id"], "lot10")
        self.assertIsNone(final["incomplete"]["cd_nm"])
