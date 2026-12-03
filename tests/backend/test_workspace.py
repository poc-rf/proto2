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
from backend.services.recommendation import conformal, proposal, validate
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
        self.processed = root / "processed"
        self.processed.mkdir()
        self.named = root / "datasets"
        self.app = create_app(self.processed, root, root / "workspace.sqlite3")
        self.client = TestClient(self.app)
        for split, names in (("train", [f"{index:02d}" for index in range(24)]), ("test", ["b", "a"])):
            parquet.write_table(pa.Table.from_pylist([
                {
                    "recipe_id": f"{split}-{name}", "lot_id": f"lot-{lot}",
                    "mv_example": [0.45, 0.5, 0.55, 0.6][lot - 1],
                    "mv_expose_field_r01_c01_exposure_dose": 0.45,
                    "mv_expose_field_r01_c01_focus_offset": 0.45,
                    "cd_nm": 38.02,
                }
                for name in names for lot in range(1, 5)
            ]), self.processed / f"data_{split}.parquet")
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

    def test_example_runs_without_model_and_only_reads_test_history_after_confirmation(self):
        command = {"kind": "example", "expected_revision": 0, "request_id": "example-1"}
        history_calls = []
        read_history = RecipeData.history

        def track_history(reader, split, recipe_id, columns=None):
            history_calls.append(split)
            return read_history(reader, split, recipe_id, columns)

        with (
            patch("backend.http.conversations.routes.select_provider", side_effect=AssertionError("example called provider")),
            patch.object(RecipeData, "history", track_history),
        ):
            response = self.send(**command)
            self.assertEqual(response.status_code, 200, response.text)
            conversation = response.json()
            self.assertEqual(conversation["revision"], 1)
            example = self.client.get("/api/scenarios").json()["items"][0]["example_query"]
            self.assertEqual(conversation["messages"][0]["text"], example)
            self.assertEqual(self.send(**command).json(), conversation)
            self.assertEqual(self.send(**{**command, "request_id": "again", "expected_revision": 1}).status_code, 409)

            path = "/api/comparisons/" + conversation["messages"][-1]["comparison_id"]
            ranked = self.client.get(path).json()
            self.assertEqual(ranked["state"], "ranked")
            self.assertEqual((ranked["target"], ranked["tolerance"], ranked["cv_unit"]), (42.4, 0.2, "nm"))
            self.assertEqual(ranked["test_recipe"]["recipe_id"], "test-a")
            self.assertEqual(history_calls, [])

            proposal = self.client.post(path + "/candidate", json={
                "request_id": "example-candidate", "expected_revision": ranked["revision"], **ranked["eligible"][0],
            })
            self.assertEqual(proposal.status_code, 200, proposal.text)
            self.assertEqual(proposal.json()["state"], "proposed")
            self.assertNotIn("test", history_calls)
            confirmation = self.client.post(path + "/confirmation", json={
                "request_id": "example-confirmation", "expected_revision": proposal.json()["revision"],
            })
            self.assertEqual(confirmation.status_code, 200, confirmation.text)
            result = confirmation.json()
            self.assertEqual(result["state"], "evaluated")
            self.assertEqual([column["lot"] for column in result["evaluation"]["columns"][:4]], [1, 2, 3, 4])
            self.assertTrue(all(column["cd_nm"]["unit"] == "nm" for column in result["evaluation"]["columns"]))
            self.assertEqual(history_calls.count("test"), 1)

    def test_named_test_dataset_is_selected_and_pinned_through_confirmation(self):
        named = self.named / "pilot"
        named.mkdir(parents=True)
        incomplete = self.named / "incomplete"
        incomplete.mkdir()
        train = self.processed / "data_train.parquet"
        (incomplete / train.name).write_bytes(train.read_bytes())
        (named / train.name).write_bytes(train.read_bytes())
        test_file = named / "data_test.parquet"
        test = parquet.read_table(self.processed / test_file.name).slice(0, 4)
        test = test.set_column(0, "recipe_id", pa.array(["pilot-holdout"] * 4))
        parquet.write_table(test, test_file)
        scenarios = self.client.get("/api/scenarios").json()["items"]
        self.assertEqual([item["scenario_id"] for item in scenarios], ["processed", "pilot"])
        pilot = {key: scenarios[1][key] for key in ("scenario_id", "scenario_version")}
        published = self.client.get("/api/recipes", params={**pilot, "set": "test"}).json()
        self.assertEqual([recipe["recipe_id"] for recipe in published["items"]], ["pilot-holdout"])

        invalid = dict(pilot, scenario_version="stale")
        rejected = self.send(kind="example", request_id="stale", expected_revision=0, dataset_selection={"test": invalid})
        self.assertEqual(rejected.status_code, 409)
        response = self.send(kind="example", request_id="named", expected_revision=0, dataset_selection={"test": pilot})
        self.assertEqual(response.status_code, 200, response.text)
        record = response.json()
        self.assertEqual(record["reference_scope"]["scenario_id"], "processed")
        self.assertEqual(record["dataset_selection"], {"train": None, "test": pilot})
        path = "/api/comparisons/" + record["messages"][-1]["comparison_id"]
        ranked = self.client.get(path).json()
        self.assertEqual(ranked["test_recipe"]["recipe_id"], "pilot-holdout")
        self.assertTrue(all(recipe["recipe_id"].startswith("train-") for recipe in ranked["eligible"]))
        candidate = self.client.post(path + "/candidate", json={
            "request_id": "pilot-candidate", "expected_revision": 1, **ranked["eligible"][0],
        })
        self.assertEqual(candidate.status_code, 200, candidate.text)
        confirmation = self.client.post(path + "/confirmation", json={
            "request_id": "pilot-confirmation", "expected_revision": 2,
        })
        self.assertEqual(confirmation.status_code, 200, confirmation.text)
        result = confirmation.json()
        self.assertEqual(result["state"], "evaluated")
        self.assertEqual({column["recipe_id"] for column in result["evaluation"]["columns"][:4]}, {"pilot-holdout"})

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
        self.assertEqual((catalog["reference_count"], catalog["test_count"]), (24, 2))
        request = {"kind": "text", "request_id": "msg", "expected_revision": 0, "text": "Recommend"}
        with patch.object(ResponsesProvider, "create_response", side_effect=[
            call("rank_recipes", {"target": 40, "tolerance": 0.12}),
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
            self.assertAlmostEqual(proposed["prediction_snapshot"]["cd_nm"]["value"], 40, delta=0.12)
            self.assertNotIn("evaluation", proposed)
            self.assertEqual(ranked["test_recipe"]["recipe_id"], "test-a")
            self.assertNotIn("test", history_calls)
            evaluated = change("confirmation", 2)
            self.assertEqual(history_calls.count("test"), 1)
        self.assertEqual(evaluated["state"], "evaluated")
        self.assertEqual(len(evaluated["evaluation"]["columns"]), 5)
        self.assertTrue(all(row["total"] == 3 for row in evaluated["evaluation"]["scores"]))
        self.assertEqual(evaluated["evaluation"]["lot4_passed"],
                         evaluated["evaluation"]["scores"][-1]["matched"] >= 3)
        report = self.client.get("/api/workspace/recommendations/" + comparison_id).json()
        self.assertEqual(report["cv_unit"], "nm")
        target = report["result_analysis"]["target"]
        self.assertEqual((target["lower_nm"], target["upper_nm"]), ("39.88", "40.12"))
        stages = report["validation"]["modules"]
        self.assertEqual(stages["physics_round_trip"]["status"], "pass")
        self.assertEqual(stages["grounding"]["status"], "pass")
        conformal = stages["conformal"]
        self.assertEqual(conformal["calibration_count"], 9)
        self.assertTrue(set(conformal["calibration_recipe_ids"]).isdisjoint(
            candidate["recipe_id"] for candidate in ranked["eligible"]
        ))
        self.assertTrue(all(recipe.startswith("train-") for recipe in conformal["calibration_recipe_ids"]))
        self.assertEqual(conformal["status"], "pass")
        self.assertEqual(conformal["coverage"], {"covered": 3, "total": 3, "fraction": 1.0})
        self.assertEqual(conformal["nominal_coverage"], 0.9)
        self.assertTrue(set(conformal["holdout_recipe_ids"]).isdisjoint(
            {*conformal["calibration_recipe_ids"], *(candidate["recipe_id"] for candidate in ranked["eligible"])}
        ))
        self.assertTrue(all(recipe.startswith("train-") for recipe in conformal["holdout_recipe_ids"]))
        self.assertGreater(len(report["result_analysis"]["progress"]["points"]), 1)
        self.assertEqual(report["result_analysis"]["adjustments"]["recommended_changes"], len(report["changes"]))
        self.assertTrue(report["changes"])
        self.assertEqual(self.client.get("/api/conversations?history_only=true").json()["items"][0]["title"], "Recommend")

        with patch.object(ResponsesProvider, "create_response", side_effect=[
            call("read_recommendation_report", {}),
            message("Read stored report."),
        ]) as provider:
            followup = self.send(kind="text", request_id="report", expected_revision=1, text="Show dashboard")
        self.assertEqual(followup.status_code, 200, followup.text)
        first_input = provider.call_args_list[0].args[0]["input"]
        self.assertEqual([(item["type"], item["role"]) for item in first_input], [
            ("message", "user"), ("message", "assistant"), ("message", "user"),
        ])
        self.assertEqual(followup.json()["messages"][-1]["comparison_id"], comparison_id)
        self.assertEqual(len(followup.json()["comparisons"]), 1)
        evidence = json.loads(provider.call_args.args[0]["input"][-1]["output"])
        self.assertEqual(evidence["result_analysis"], report["result_analysis"])
        self.assertEqual(evidence["validation"], report["validation"])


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
            call("ask_recipe_goal", {"prompt": "Select a CD in nm"}), message("Select a CD in nm"),
            message("Confirmed"),
        ]):
            first = self.send(kind="text", request_id="question", expected_revision=0, text="Recommend")
            pending = first.json()
            self.assertEqual(pending["state"], "awaiting_answer")
            updated = self.send(kind="answer", request_id="answer", expected_revision=1,
                                question_id=pending["question_id"], value="40")
            self.assertEqual(updated.status_code, 200, updated.text)
        self.assertEqual(updated.json()["state"], "ready")


class RecommendationVerificationTests(unittest.TestCase):
    def test_conformal_distinguishes_holdout_coverage_from_target_containment(self):
        seed = {
            "mv_expose_field_r01_c01_exposure_dose": 0.5,
            "mv_expose_field_r01_c01_focus_offset": 0.5,
        }
        calibration = {f"c{i}": {**seed, "cd_nm": 40 + i / 100} for i in range(1, 10)}
        holdout = {f"h{i}": {**seed, "cd_nm": 40.03} for i in range(8)}
        holdout["h8"] = {**seed, "cd_nm": 40.2}

        result = conformal({"cd_nm": 40}, calibration, holdout, 40, 0.05)
        self.assertEqual(result["status"], "fail")
        self.assertEqual(result["target_relation"], "overlap")
        self.assertEqual(result["quantile_rank"], 9)
        self.assertAlmostEqual(float(result["radius_nm"]), 0.09)
        self.assertEqual(result["coverage"]["covered"], 8)

        accepted = conformal({"cd_nm": 40}, calibration, {**holdout, "h9": holdout["h0"]}, 40, 0.05)
        self.assertEqual(accepted["status"], "pass")
        self.assertEqual(accepted["target_relation"], "overlap")
        self.assertEqual(conformal({"cd_nm": 40}, calibration, calibration, 40, 0.05)["status"], "not_evaluated")
        self.assertEqual(conformal({"cd_nm": 40}, {}, holdout, 40, 0.05)["status"], "not_evaluated")


    def test_replay_mismatch_and_insufficient_calibration_are_distinguished(self):
        seed = {
            "mv_expose_field_r01_c01_exposure_dose": 0.4,
            "mv_expose_field_r01_c01_focus_offset": 0.4,
        }
        snapshot, evidence = proposal(seed, 38, 0.12)
        report = validate(snapshot, seed, evidence, {}, {}, 38, 0.12)["modules"]
        self.assertEqual(report["physics_round_trip"]["status"], "pass")
        self.assertEqual(report["conformal"]["status"], "not_evaluated")
        snapshot["cd_nm"] += 0.4
        report = validate(snapshot, seed, evidence, {}, {}, 38, 0.12)["modules"]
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
