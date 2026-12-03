import os
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
import pyarrow as pa
from pyarrow import parquet

from backend.adapters.parquet import RecipeData
from backend.adapters.responses import ResponsesProvider
from backend.services.recommendation import proposal, validate
from backend.app import create_app


def call(name, arguments):
    return {"status": "completed", "output": [{
        "type": "function_call", "name": name, "call_id": "call-1", "arguments": json.dumps(arguments),
    }]}


def message(text):
    return {"status": "completed", "output": [{
        "type": "message", "role": "assistant", "content": [{"type": "output_text", "text": text}],
    }]}


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.app = create_app(root, root, root / "workspace.sqlite3")
        self.client = TestClient(self.app)
        for split, names in (("train", list("abcdefgh")), ("test", ["a"])):
            parquet.write_table(pa.Table.from_pylist([
                {
                    "recipe_id": f"{split}-{name}", "lot_id": f"lot-{lot}",
                    "mv_example": [0.45, 0.5, 0.55, 0.6][lot - 1],
                    "mv_expose_field_r01_c01_exposure_dose": 0.45,
                    "mv_expose_field_r01_c01_focus_offset": 0.45,
                    "cv_linewidth": 0.45 + (i + 1) / 10000,
                }
                for i, name in enumerate(names) for lot in range(1, 5)
            ]), root / f"data_{split}.parquet")
        self.settings = {
            "expected_revision": 0, "request_id": "settings-1",
            "providers": [{
                "provider_id": "local", "type": "local", "protocol": "openai_compatible",
                "base_url": "http://127.0.0.1:8001/v1", "auth_ref": None, "enabled_models": ["model"],
            }],
            "default_model": {"provider_id": "local", "model_id": "model"},
        }
        response = self.client.put("/api/settings/providers", json=self.settings)
        self.assertEqual(response.status_code, 200, response.text)
        self.conversation = self.client.post("/api/conversations", json={"request_id": "create-1"}).json()
        self.conversation_path = "/api/conversations/" + self.conversation["conversation_id"]

    def send(self, **command):
        return self.client.post(self.conversation_path + "/messages", json=command)

    def test_tools_round_trip_rank_sources_and_evaluate(self):
        definitions = self.client.get("/api/agent/tools").json()["tools"]
        for definition in definitions:
            self.assertEqual(definition.keys(), {"type", "name", "description", "parameters", "strict"})
            self.assertEqual(definition["type"], "function")
            self.assertTrue(definition["strict"])
            schema = definition["parameters"]
            self.assertFalse(schema["additionalProperties"])
            self.assertEqual(set(schema["required"]), set(schema["properties"]))
        catalog = self.client.get("/api/scenarios").json()["items"][0]
        self.assertEqual((catalog["reference_count"], catalog["test_count"]), (8, 1))
        request = {"kind": "text", "request_id": "msg", "expected_revision": 0, "text": "Recommend"}
        with patch.object(ResponsesProvider, "create_response", side_effect=[
            call("rank_recipes", {"target": 0.5, "tolerance": 0.003, "test_recipe_id": None}),
            message("Train-a is closest."),
        ]) as provider:
            response = self.send(**request)
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(self.send(**request).status_code, 200)
        self.assertEqual(provider.call_count, 2)
        second = provider.call_args.args[0]
        self.assertFalse(second["store"])
        self.assertEqual(second["tools"], definitions)
        result_item = second["input"][-1]
        self.assertEqual(result_item["type"], "function_call_output")
        self.assertEqual(result_item["call_id"], "call-1")
        comparison_id = response.json()["messages"][-1]["comparison_id"]
        url = "/api/comparisons/" + comparison_id
        ranked = self.client.get(url).json()
        self.assertEqual(ranked["state"], "ranked")
        source = self.client.get(url + "/details/sources", params={"revision": 1, "reference_index": 0}).json()
        first = source["table"]["columns"][0]["provenance"]["source_ref"]
        self.assertEqual(self.client.get(url + "/source-record", params={
            "source_ref": first, "source_record": 1, "reference_index": 0,
        }).status_code, 200)
        self.assertEqual(self.client.get(url + "/source-record", params={
            "source_ref": "invalid", "source_record": 1, "reference_index": 0,
        }).status_code, 404)
        def change(action, revision, **selection):
            response = self.client.post(url + "/" + action, json={
                "request_id": action, "expected_revision": revision, **selection,
            })
            self.assertEqual(response.status_code, 200, response.text)
            return response.json()
        history_calls = []
        read_history = RecipeData.history
        def track_history(reader, split, recipe_id, columns=None):
            history_calls.append(split)
            return read_history(reader, split, recipe_id, columns)

        with patch.object(RecipeData, "history", track_history):
            proposed = change("candidate", 1, **ranked["eligible"][0])
            self.assertEqual(proposed["state"], "proposed")
            self.assertEqual(proposed["prediction_snapshot"]["kind"], "gp_bo")
            self.assertAlmostEqual(proposed["prediction_snapshot"]["cd_nm"]["value"], 0.5, delta=0.003)
            self.assertNotIn("evaluation", proposed)
            fixed = change("confirmation", 2)
            self.assertEqual(fixed["state"], "fixed")
            self.assertNotIn("test", history_calls)
            evaluated = change("evaluation", 3, **fixed["evaluation_targets"][0])
            self.assertEqual(history_calls.count("test"), 1)
        self.assertEqual(evaluated["state"], "evaluated")
        self.assertEqual(len(evaluated["evaluation"]["columns"]), 5)
        self.assertTrue(all(row["total"] == 3 for row in evaluated["evaluation"]["scores"]))
        report = self.client.get("/api/workspace/recommendations/" + comparison_id).json()
        self.assertEqual(report["cv_unit"], "normalized")
        stages = report["validation"]["modules"]
        self.assertEqual(stages["physics_round_trip"]["status"], "pass")
        self.assertEqual(stages["grounding"]["status"], "pass")
        conformal = stages["conformal"]
        self.assertEqual(conformal["calibration_count"], 4)
        self.assertTrue(set(conformal["calibration_recipe_ids"]).isdisjoint(
            candidate["recipe_id"] for candidate in ranked["eligible"]
        ))
        self.assertTrue(all(recipe.startswith("train-") for recipe in conformal["calibration_recipe_ids"]))
        self.assertEqual(conformal["status"], "pass")
        self.assertEqual(conformal["coverage"], {"covered": 4, "total": 4})
        self.assertGreater(len(report["result_analysis"]["progress"]["points"]), 1)
        self.assertTrue(report["changes"])
        self.assertEqual(self.client.get("/api/conversations?history_only=true").json()["items"][0]["title"], "Recommend")

    def test_questions_cancellation_and_provider_restriction(self):
        body = {"kind": "text", "request_id": "cancel-me", "expected_revision": 0, "text": "Cancelled"}
        cancelled = self.client.post(self.conversation_path + "/messages/cancel", json=body).json()
        self.assertTrue(cancelled["cancelled"])
        self.assertEqual(self.send(**body).json()["messages"], [])
        self.assertEqual(self.client.post("/api/settings/providers/models", json={
            "base_url": "https://other.invalid/v1", "type": "inhouse",
            "protocol": "openai_compatible", "auth_ref": None,
        }).status_code, 422)
        with patch.object(ResponsesProvider, "create_response", side_effect=[
            call("ask_recipe_goal", {"prompt": "Select a normalized value"}), message("Select a normalized value"),
            message("Confirmed"),
        ]):
            first = self.send(kind="text", request_id="question", expected_revision=0, text="Recommend")
            pending = first.json()
            self.assertEqual(pending["state"], "awaiting_answer")
            updated = self.send(kind="answer", request_id="answer", expected_revision=1,
                                question_id=pending["question_id"], value="0.5")
            self.assertEqual(updated.status_code, 200, updated.text)
        self.assertEqual(updated.json()["state"], "ready")


class RecommendationVerificationTests(unittest.TestCase):
    def test_replay_mismatch_and_insufficient_calibration_are_distinguished(self):
        seed = {
            "mv_expose_field_r01_c01_exposure_dose": 0.4,
            "mv_expose_field_r01_c01_focus_offset": 0.4,
        }
        snapshot, evidence = proposal(seed, 0.45, 0.003)
        report = validate(snapshot, seed, evidence, [], 0.45, 0.003)["modules"]
        self.assertEqual(report["physics_round_trip"]["status"], "pass")
        self.assertEqual(report["conformal"]["status"], "not_evaluated")
        snapshot["cv_linewidth"] += 0.01
        report = validate(snapshot, seed, evidence, [], 0.45, 0.003)["modules"]
        self.assertEqual(report["physics_round_trip"]["status"], "fail")
        self.assertEqual(report["conformal"]["status"], "not_evaluated")


class ModelSettingsDefaultsTests(unittest.TestCase):
    def test_fresh_settings_uses_local_llama_app_and_preserves_operator_override(self):
        directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        with TestClient(create_app(directory, directory, directory / "workspace.sqlite3")) as client:
            with patch.dict(os.environ, {"PROTO2_RESPONSES_BASE_URL": "", "PROTO2_AGENT_MODEL": ""}):
                initial = client.get("/api/settings/providers").json()
                self.assertEqual(initial["providers"], [{
                    "provider_id": "llama-app", "type": "local", "protocol": "openai_compatible",
                    "base_url": "http://127.0.0.1:9931/v1", "auth_ref": None, "enabled_models": [],
                }])
                self.assertIsNone(initial["default_model"])

            with patch.dict(os.environ, {
                "PROTO2_RESPONSES_BASE_URL": "http://127.0.0.1:8080/v1", "PROTO2_AGENT_MODEL": "custom",
            }):
                configured = client.get("/api/settings/providers").json()
                self.assertEqual(configured["providers"][0]["base_url"], "http://127.0.0.1:8080/v1")
                self.assertEqual(configured["default_model"]["model_id"], "custom")


class WorkspaceEntryTests(unittest.TestCase):
    def test_root_and_retired_preview_urls_open_the_connected_workspace(self):
        directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (directory / "index.html").write_text("<html><head></head><body>Workspace</body></html>")
        with TestClient(create_app(directory, directory, directory / "workspace.sqlite3")) as client:
            for entry in ("/", "/index.html", "/prototype.html"):
                with self.subTest(entry=entry):
                    redirect = client.get(entry, follow_redirects=False)
                    self.assertEqual(redirect.status_code, 307)
                    self.assertEqual(redirect.headers["location"], "/workspace")
            connected = client.get("/")
            self.assertEqual(connected.url.path, "/workspace")
            self.assertIn('<meta name="recipeforge-api" content="/api">', connected.text)
