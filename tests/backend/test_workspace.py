import os
import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
import pyarrow as pa
from pyarrow import parquet

from backend.adapters.parquet import RecipeData
from backend.adapters.responses import ResponsesProvider
from backend.adapters.storage import Store
from backend.workspace.comparisons import ComparisonWorkflow
from backend.workspace.recommendation import conformal, proposal, validate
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
        self.app = create_app(self.processed, root / "workspace.sqlite3")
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

    def test_example_runs_without_model_and_returns_evaluated_result_without_confirmation(self):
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
            result = self.client.get(path).json()
            self.assertEqual(result["state"], "evaluated")
            self.assertEqual(result["candidate"], result["eligible"][0])
            self.assertEqual((result["target"], result["tolerance"], result["cv_unit"]), (42.4, 0.2, "nm"))
            self.assertEqual(result["test_recipe"]["recipe_id"], "test-a")
            self.assertEqual(history_calls, ["train", "train", "test"])
            self.assertNotIn("candidate_a2ui_messages", result)
            self.assertEqual([column["lot"] for column in result["evaluation"]["columns"][:4]], [1, 2, 3, 4])
            self.assertTrue(all(column["cd_nm"]["unit"] == "nm" for column in result["evaluation"]["columns"]))
            self.assertIn("LOT4 MV 일치율", conversation["messages"][-1]["text"])
            self.assertEqual(self.client.get("/api/workspace/validation-summary").json()["total"], 1)

    def test_failed_test_evaluation_saves_no_partial_result_and_can_retry(self):
        test_file = self.processed / "data_test.parquet"
        original = test_file.read_bytes()
        parquet.write_table(parquet.read_table(test_file).slice(0, 3), test_file)
        command = {"kind": "example", "expected_revision": 0, "request_id": "retry-evaluation"}
        failed = self.send(**command)
        self.assertEqual(failed.status_code, 422)
        self.assertEqual(failed.json()["error"]["code"], "invalid_history")
        saved = self.client.get(self.conversation_path).json()
        self.assertEqual((saved["revision"], saved["messages"], saved["comparisons"]), (0, [], []))
        self.assertEqual(self.client.get("/api/workspace/recommendations").json()["items"], [])
        test_file.write_bytes(original)
        response = self.send(**command)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["comparisons"][0]["state"], "evaluated")

    def test_delete_conversation_removes_saved_results_and_cannot_be_replayed_into_existence(self):
        conversation = self.send(kind="example", expected_revision=0, request_id="deleted-example").json()
        self.assertEqual(conversation["state"], "ready")
        other = self.client.post("/api/conversations", json={"request_id": "keep-conversation"}).json()
        comparison_id = conversation["messages"][-1]["comparison_id"]
        path = f"/api/comparisons/{comparison_id}"
        self.assertEqual(self.client.get(path).json()["state"], "evaluated")
        report = "/api/workspace/recommendations/" + comparison_id
        self.assertEqual(self.client.get(report).status_code, 200)

        for _ in range(2):
            deleted = self.client.delete(self.conversation_path)
            self.assertEqual(deleted.status_code, 204)
            self.assertEqual(deleted.content, b"")

        self.assertEqual(self.client.get(self.conversation_path).status_code, 404)
        self.assertEqual(self.client.get(path).status_code, 404)
        self.assertEqual(self.client.get(report).status_code, 404)
        self.assertEqual(self.client.get("/api/workspace/validation-summary").json()["total"], 0)
        self.assertEqual(self.client.get("/api/conversations").json()["items"][0]["conversation_id"],
                         other["conversation_id"])
        self.assertEqual(self.client.get("/api/conversations?history_only=true").json()["items"], [])
        self.assertEqual(self.send(kind="example", expected_revision=0, request_id="deleted-example").status_code, 404)
        self.assertEqual(self.client.post("/api/conversations", json={"request_id": "create-1"}).status_code, 404)

    def test_test_evaluation_rejects_duplicate_missing_and_unnumbered_lots(self):
        test_file = self.processed / "data_test.parquet"
        test = parquet.read_table(test_file).slice(0, 4)
        ids = test.schema.get_field_index("lot_id")
        for last_id in ("lot-3", "lot-5", "lot-unknown", None):
            with self.subTest(last_id=last_id):
                lots = pa.array(["lot-1", "lot-2", "lot-3", last_id])
                parquet.write_table(test.set_column(ids, "lot_id", lots), test_file)
                failed = self.send(kind="example", expected_revision=0, request_id="invalid-lots")
                self.assertEqual(failed.status_code, 422, failed.text)
                self.assertEqual(failed.json()["error"]["code"], "invalid_history")
        saved = self.client.get(self.conversation_path).json()
        self.assertEqual((saved["revision"], saved["messages"], saved["comparisons"]), (0, [], []))
        lots = pa.array(["test-b_lot_0004", "test-b_lot_0001", "test-b_lot_0003", "test-b_lot_0002"])
        parquet.write_table(test.set_column(ids, "lot_id", lots), test_file)
        result = self.send(kind="example", expected_revision=0, request_id="invalid-lots")
        self.assertEqual(result.status_code, 200, result.text)
        comparison_id = result.json()["comparisons"][0]["comparison_id"]
        evaluation = self.client.get(f"/api/comparisons/{comparison_id}").json()["evaluation"]
        self.assertTrue(evaluation["columns"][3]["provenance"]["source_ref"].endswith(":test-b_lot_0004"))

    def test_automatic_test_evaluation_allows_other_writes_and_replays_only_one_result(self):
        command = {"kind": "example", "request_id": "evaluation-lock", "expected_revision": 0}
        started, release = Event(), Event()
        evaluate = ComparisonWorkflow.evaluate

        def wait_for_other_writer(workflow, record):
            started.set()
            if not release.wait(5):
                raise AssertionError("comparison held the SQLite write transaction")
            return evaluate(workflow, record)

        with patch.object(ComparisonWorkflow, "evaluate", wait_for_other_writer):
            with ThreadPoolExecutor() as pool:
                pending = pool.submit(self.send, **command)
                try:
                    self.assertTrue(started.wait(5))
                    unrelated = pool.submit(self.client.post, "/api/conversations", json={"request_id": "unrelated"})
                    self.assertEqual(unrelated.result(timeout=2).status_code, 200)
                finally:
                    release.set()
                result = pending.result(timeout=5)
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(self.send(**command).json(), result.json())
        self.assertEqual(result.json()["revision"], 1)
        self.assertEqual([item["state"] for item in result.json()["comparisons"]], ["evaluated"])

    def test_named_test_dataset_is_selected_and_used_by_automatic_evaluation(self):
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
        result = self.client.get(path).json()
        self.assertEqual(result["test_recipe"]["recipe_id"], "pilot-holdout")
        self.assertTrue(all(recipe["recipe_id"].startswith("train-") for recipe in result["eligible"]))
        self.assertEqual(result["state"], "evaluated")
        self.assertEqual({column["recipe_id"] for column in result["evaluation"]["columns"][:4]}, {"pilot-holdout"})

    def test_named_dataset_and_new_conversation_work_without_default_files(self):
        named = self.named / "pilot"
        named.mkdir(parents=True)
        for split in ("train", "test"):
            original = self.processed / f"data_{split}.parquet"
            original.rename(named / original.name)
        scenarios = self.client.get("/api/scenarios")
        self.assertEqual(scenarios.status_code, 200, scenarios.text)
        self.assertEqual([item["scenario_id"] for item in scenarios.json()["items"]], ["pilot"])
        scope = {key: scenarios.json()["items"][0][key] for key in ("scenario_id", "scenario_version")}
        for split, count in (("reference", 24), ("test", 2)):
            recipes = self.client.get("/api/recipes", params={**scope, "set": split})
            self.assertEqual(recipes.status_code, 200, recipes.text)
            self.assertEqual(len(recipes.json()["items"]), count)
        created = self.client.post("/api/conversations", json={"request_id": "named-only"})
        self.assertEqual(created.status_code, 200, created.text)
        conversation_id = created.json()["conversation_id"]
        self.assertEqual(created.json()["revision"], 0)
        result = self.client.post(f"/api/conversations/{conversation_id}/messages", json={
            "kind": "example", "expected_revision": 0, "request_id": "named-recommendation",
            "dataset_selection": {"train": scope, "test": scope},
        })
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(result.json()["comparisons"][0]["state"], "evaluated")

    def test_saved_comparison_can_read_original_train_source_from_existing_archive(self):
        outputs = tuple(self.processed / f"data_{split}.parquet" for split in ("train", "test"))
        result = self.send(kind="example", expected_revision=0, request_id="previous-source")
        comparison_id = result.json()["comparisons"][0]["comparison_id"]
        path = f"/api/comparisons/{comparison_id}"
        revision = self.client.get(path).json()["revision"]
        source_path = path + "/details/sources"
        params = {"revision": revision, "reference_index": 0}
        before = self.client.get(source_path, params=params).json()
        first = before["table"]["columns"][0]["provenance"]["source_ref"]
        record_params = {"source_ref": first, "source_record": 1, "reference_index": 0}
        original = self.client.get(path + "/source-record", params=record_params)
        self.assertEqual(original.status_code, 200, original.text)

        archive = self.processed / ".split-versions" / ("a" * 32)
        archive.mkdir(parents=True)
        for output in outputs:
            (archive / output.name).write_bytes(output.read_bytes())
            table = parquet.read_table(output)
            values = pa.array([44.0] * table.num_rows)
            table = table.set_column(table.schema.get_field_index("cd_nm"), "cd_nm", values)
            parquet.write_table(table, output)

        self.assertEqual(self.client.get(source_path, params={"revision": revision}).status_code, 200)
        after = self.client.get(source_path, params=params)
        self.assertEqual(after.status_code, 200, after.text)
        self.assertEqual(after.json(), before)
        self.assertEqual(self.client.get(path + "/source-record", params=record_params).json(), original.json())

    def test_tools_prepare_recommendation_read_sources_and_evaluate(self):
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
        request = {"kind": "text", "request_id": "msg", "expected_revision": 0, "text": "목표 CD 40 nm, 공차 0.12 nm로 추천"}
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
        evaluated = self.client.get(url).json()
        self.assertEqual(evaluated["state"], "evaluated")
        self.assertEqual(evaluated["candidate"], evaluated["eligible"][0])
        self.assertNotIn("candidate_a2ui_messages", evaluated)
        tool_output = json.loads(result_item["output"])
        self.assertEqual(tool_output["state"], "evaluated")
        self.assertEqual(tool_output["candidate"], evaluated["candidate"])
        self.assertEqual(tool_output["test_recipe"], evaluated["test_recipe"])
        self.assertEqual(tool_output["tolerance_nm"], 0.12)
        self.assertEqual(tool_output["test_lot4"], evaluated["evaluation"]["scores"][-1])
        self.assertEqual(tool_output["test_lot4_passed"], evaluated["evaluation"]["lot4_passed"])
        self.assertEqual(evaluated["prediction_snapshot"]["kind"], "gp_bo")
        self.assertAlmostEqual(evaluated["prediction_snapshot"]["cd_nm"]["value"], 40, delta=0.12)
        self.assertEqual(evaluated["test_recipe"]["recipe_id"], "test-a")
        source = self.client.get(url + "/details/sources", params={
            "revision": evaluated["revision"], "reference_index": 0,
        }).json()
        first = source["table"]["columns"][0]["provenance"]["source_ref"]
        self.assertEqual(self.client.get(url + "/source-record", params={
            "source_ref": first, "source_record": 1, "reference_index": 0,
        }).status_code, 200)
        self.assertEqual(self.client.get(url + "/source-record", params={
            "source_ref": "invalid", "source_record": 1, "reference_index": 0,
        }).status_code, 404)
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
            candidate["recipe_id"] for candidate in evaluated["eligible"]
        ))
        self.assertTrue(all(recipe.startswith("train-") for recipe in conformal["calibration_recipe_ids"]))
        self.assertEqual(conformal["status"], "pass")
        self.assertEqual(conformal["coverage"], {"covered": 3, "total": 3, "fraction": 1.0})
        self.assertEqual(conformal["nominal_coverage"], 0.9)
        self.assertTrue(set(conformal["holdout_recipe_ids"]).isdisjoint(
            {*conformal["calibration_recipe_ids"], *(candidate["recipe_id"] for candidate in evaluated["eligible"])}
        ))
        self.assertTrue(all(recipe.startswith("train-") for recipe in conformal["holdout_recipe_ids"]))
        self.assertGreater(len(report["result_analysis"]["progress"]["points"]), 1)
        self.assertEqual(report["result_analysis"]["adjustments"]["recommended_changes"], len(report["changes"]))
        self.assertTrue(report["changes"])
        self.assertEqual(self.client.get("/api/conversations?history_only=true").json()["items"][0]["title"], request["text"])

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


    def test_cd_target_waits_for_tolerance_before_evaluation(self):
        with patch.object(ResponsesProvider, "create_response", side_effect=[
            call("rank_recipes", {"target": 41, "tolerance": 0.2}),
            message("공차를 입력해 주세요."),
        ]) as provider:
            response = self.send(kind="text", request_id="cd-41", expected_revision=0,
                                 text="목표 cd 41인 레시피 찾아줄래")
        self.assertEqual(response.status_code, 200, response.text)
        pending = response.json()
        self.assertEqual(pending["state"], "awaiting_answer")
        self.assertEqual(pending["question"]["field"], "tolerance")
        self.assertEqual(pending["question"]["target"], 41)
        self.assertEqual(pending["comparisons"], [])
        self.assertEqual(provider.call_count, 1)
        self.assertEqual(self.client.get("/api/workspace/validation-summary").json()["total"], 0)

        updated = self.send(kind="answer", request_id="tol-41", expected_revision=1,
                            question_id=pending["question_id"], value="0.2")
        self.assertEqual(updated.status_code, 200, updated.text)
        conversation = updated.json()
        self.assertIsNone(conversation["question_id"])
        comparison_id = conversation["comparisons"][0]["comparison_id"]
        comparison = self.client.get("/api/comparisons/" + comparison_id).json()
        self.assertEqual((comparison["target"], comparison["tolerance"], comparison["state"]),
                         (41, 0.2, "evaluated"))

    def test_explicit_reuse_uses_the_previous_confirmed_conditions(self):
        with patch.object(ResponsesProvider, "create_response", side_effect=[
            call("rank_recipes", {"target": 58, "tolerance": 1}), message("평가 완료"),
            call("rank_recipes", {"target": 58, "tolerance": 1}), message("다시 평가했습니다."),
        ]):
            first = self.send(kind="text", request_id="conditions", expected_revision=0,
                              text="목표 CD 41 nm, 공차 0.2 nm")
            self.assertEqual(first.status_code, 200, first.text)
            reused = self.send(kind="text", request_id="reuse-conditions", expected_revision=1,
                               text="이전 조건 그대로 다시 평가해 줘.")
            self.assertEqual(reused.status_code, 200, reused.text)
        for response in (first, reused):
            comparison_id = response.json()["messages"][-1]["comparison_id"]
            result = self.client.get("/api/comparisons/" + comparison_id).json()
            self.assertEqual((result["target"], result["tolerance"], result["state"]), (41, 0.2, "evaluated"))

    def test_tool_cannot_report_success_for_an_invalid_test_dataset(self):
        test_file = self.processed / "data_test.parquet"
        parquet.write_table(parquet.read_table(test_file).slice(0, 3), test_file)
        with patch.object(ResponsesProvider, "create_response", side_effect=[
            call("rank_recipes", {"target": 41, "tolerance": 0.2}),
            message("추천 완료"),
        ]) as provider:
            response = self.send(kind="text", request_id="invalid-test", expected_revision=0,
                                 text="목표 CD 41 nm, 공차 0.2 nm로 추천해 줘")
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json()["error"]["code"], "invalid_history")
        self.assertEqual(provider.call_count, 1)
        self.assertEqual(self.client.get(self.conversation_path).json()["messages"], [])

    def test_message_replay_returns_its_original_revision_after_later_messages(self):
        first = {"kind": "text", "request_id": "first", "expected_revision": 0, "text": "첫 질문"}
        second = {"kind": "text", "request_id": "second", "expected_revision": 1, "text": "두 번째 질문"}
        with patch.object(ResponsesProvider, "create_response", side_effect=[
            message("첫 답변"), message("두 번째 답변"),
        ]) as provider:
            original = self.send(**first)
            self.assertEqual(original.status_code, 200)
            self.assertEqual(self.send(**second).status_code, 200)
            self.assertEqual(self.send(**first).json(), original.json())
        self.assertEqual(provider.call_count, 2)
        self.assertEqual(self.client.get(self.conversation_path).json()["revision"], 2)

    def test_corrected_cd_and_converted_tolerance_are_used_in_the_evaluation(self):
        with patch.object(ResponsesProvider, "create_response", side_effect=[
            call("rank_recipes", {"target": 41, "tolerance": 200}), message("평가 완료"),
        ]):
            response = self.send(kind="text", request_id="corrected", expected_revision=0,
                                 text="목표 CD 41 말고 43 nm, 공차 200 pm로 추천")
        self.assertEqual(response.status_code, 200, response.text)
        comparison_id = response.json()["comparisons"][0]["comparison_id"]
        result = self.client.get("/api/comparisons/" + comparison_id).json()
        self.assertEqual((result["target"], result["tolerance"], result["state"]), (43, 0.2, "evaluated"))

    def test_ambiguous_or_out_of_range_conditions_require_clarification(self):
        for index, (text, field) in enumerate([
            ("목표 CD 41 pm, 공차 0.2 µm로 추천", "target"),
            ("목표 CD 41 nm, 공차 0.2 또는 0.5 nm", "tolerance"),
            ("목표 CD 41 또는 43 nm, 공차 0.2 nm", "target"),
            ("목표 CD 41에서 43 nm 사이, 공차 0.2 nm", "target"),
            ("목표 CD 41 nm와 43 nm 각각 찾아줘, 공차 0.2 nm", "target"),
            ("목표 CD 41 nm보다 큰 레시피를 찾아줘, 공차 0.2 nm", "target"),
            ("target CD greater than 41 nm, tolerance 0.2 nm", "target"),
            ("target CD 41 nm or higher, tolerance 0.2 nm", "target"),
            ("목표 CD ≥ 41 nm, 공차 0.2 nm", "target"),
            ("목표 CD 41 nm, 공차 0.2 nm 미만", "tolerance"),
            ("목표 CD 41 ±0.2 nm, 공차 0.5 nm", "tolerance"),
        ]):
            with self.subTest(text=text):
                cid = self.client.post("/api/conversations", json={"request_id": f"case-{index}"}).json()["conversation_id"]
                with patch.object(ResponsesProvider, "create_response",
                                  return_value=call("rank_recipes", {"target": 41, "tolerance": 0.2})):
                    response = self.client.post(f"/api/conversations/{cid}/messages", json={
                        "kind": "text", "request_id": "query", "expected_revision": 0, "text": text,
                    })
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(response.json()["question"]["field"], field)
                self.assertEqual(response.json()["comparisons"], [])

    def test_concurrent_retries_share_one_model_execution(self):
        command = {"kind": "text", "request_id": "duplicate", "expected_revision": 0, "text": "안녕하세요"}
        model_started, duplicate_entered, release = Event(), Event(), Event()
        original = Store.message_execution

        def note_execution(store, cid, request_id):
            if model_started.is_set():
                duplicate_entered.set()
            return original(store, cid, request_id)

        def respond_once(*args):
            model_started.set()
            self.assertTrue(release.wait(5))
            return message("안녕하세요")

        with (
            patch.object(Store, "message_execution", note_execution),
            patch.object(ResponsesProvider, "create_response", side_effect=respond_once) as provider,
            ThreadPoolExecutor(2) as pool,
        ):
            first = pool.submit(self.send, **command)
            try:
                self.assertTrue(model_started.wait(5))
                duplicate = pool.submit(self.send, **command)
                self.assertTrue(duplicate_entered.wait(5))
            finally:
                release.set()
            first_response, duplicate_response = first.result(timeout=5), duplicate.result(timeout=5)
        self.assertEqual(first_response.status_code, 200)
        self.assertEqual(duplicate_response.json(), first_response.json())
        self.assertEqual(provider.call_count, 1)
        self.assertEqual(self.client.get(self.conversation_path).json()["revision"], 1)

    def test_model_discovery_uses_structured_error_for_invalid_payloads(self):
        endpoint = {
            "base_url": "http://127.0.0.1:8001/v1", "type": "local",
            "protocol": "openai_compatible", "auth_ref": None,
        }
        for payload in ({}, {"data": 123}, {"data": [{"id": ""}]}, {"data": [None]}):
            with self.subTest(payload=payload), patch.object(ResponsesProvider, "request", return_value=payload):
                response = self.client.post("/api/settings/providers/models", json=endpoint)
                self.assertEqual(response.status_code, 502, response.text)
                self.assertEqual(response.json()["error"]["code"], "provider_invalid_response")
        with patch.object(ResponsesProvider, "request", return_value={"data": [{"id": "test-model"}]}):
            response = self.client.post("/api/settings/providers/models", json=endpoint)
        self.assertEqual(response.json()["models"], [{"id": "test-model", "label": "test-model"}])

    def test_tolerance_given_first_waits_only_for_target(self):
        with patch.object(ResponsesProvider, "create_response", return_value=
                          call("rank_recipes", {"target": None, "tolerance": 0.1})):
            response = self.send(kind="text", request_id="tol-first", expected_revision=0,
                                 text="공차 ±0.1 nm로 레시피 추천해 줘.")
        pending = response.json()
        self.assertEqual(pending["question"]["field"], "target")
        self.assertEqual(pending["question"]["tolerance"], 0.1)
        self.assertEqual(pending["comparisons"], [])

        completed = self.send(kind="answer", request_id="target-second", expected_revision=1,
                              question_id=pending["question_id"], value="41")
        self.assertEqual(completed.status_code, 200, completed.text)
        comparison_id = completed.json()["comparisons"][0]["comparison_id"]
        comparison = self.client.get("/api/comparisons/" + comparison_id).json()
        self.assertEqual((comparison["target"], comparison["tolerance"], comparison["state"]),
                         (41, 0.1, "evaluated"))

    def test_saved_tolerance_question_accepts_decimal_without_changing_target(self):
        cid = self.conversation["conversation_id"]
        prompt = "42nm 목표 CD의 공차(tolerance)를 알려주세요."
        saved = {
            **self.conversation, "revision": 1, "state": "awaiting_answer",
            "question_id": "old-tolerance", "question": {"field": "target"}, "message": prompt,
            "messages": [
                {"role": "user", "text": "목표 cd 42인 레시피 찾아줘"},
                {"role": "assistant", "text": prompt},
            ],
        }
        with Store(self.processed.parent / "workspace.sqlite3").transaction(write=True) as records:
            records.put("conversation", cid, saved)
        presented = self.client.get(self.conversation_path).json()
        self.assertEqual(presented["question"]["field"], "tolerance")
        self.assertIn("공차 적용", json.dumps(presented["a2ui_messages"], ensure_ascii=False))

        command = {
            "kind": "answer", "request_id": "specify-tolerance", "expected_revision": 1,
            "question_id": saved["question_id"],
        }
        invalid = self.send(**command, value="-0.2")
        self.assertEqual(invalid.status_code, 422)
        self.assertEqual(invalid.json()["error"]["code"], "tolerance_invalid")
        self.assertEqual(invalid.json()["error"]["field"], "value")
        with patch.object(ResponsesProvider, "create_response", side_effect=[
            call("rank_recipes", {"target": 42, "tolerance": 0.2}),
            message("42 nm, 공차 ±0.2 nm로 평가했습니다."),
        ]) as provider:
            response = self.send(**command, value="0.2")
        self.assertEqual(response.status_code, 200, response.text)
        conversation = response.json()
        self.assertEqual(conversation["messages"][-2]["text"], "공차는 ±0.2 nm입니다.")
        self.assertIn("목표 cd 42", saved["messages"][0]["text"])
        provider.assert_not_called()
        comparison_id = conversation["comparisons"][0]["comparison_id"]
        comparison = self.client.get("/api/comparisons/" + comparison_id).json()
        self.assertEqual((comparison["target"], comparison["tolerance"], comparison["state"]),
                         (42, 0.2, "evaluated"))

    def test_questions_cancellation_and_provider_restriction(self):
        body = {"kind": "text", "request_id": "cancel-me", "expected_revision": 0, "text": "Cancelled"}
        cancelled = self.client.post(self.conversation_path + "/messages/cancel", json=body).json()
        self.assertTrue(cancelled["cancelled"])
        self.assertEqual(self.send(**body).json()["messages"], [])
        self.assertEqual(self.client.post("/api/settings/providers/models", json={
            "base_url": "https://other.invalid/v1", "type": "inhouse",
            "protocol": "openai_compatible", "auth_ref": None,
        }).status_code, 422)
        with patch.object(ResponsesProvider, "create_response", return_value=call("ask_recipe_goal", {})):
            first = self.send(kind="text", request_id="question", expected_revision=0, text="Recommend")
            pending = first.json()
            self.assertEqual(pending["state"], "awaiting_answer")
            self.assertEqual(pending["question"]["field"], "target")
            self.assertEqual(pending["message"], "목표 합성 CD를 nm 단위로 입력해 주세요.")
            updated = self.send(kind="answer", request_id="answer", expected_revision=1,
                                question_id=pending["question_id"], value="40")
            self.assertEqual(updated.status_code, 200, updated.text)
        pending_tolerance = updated.json()
        self.assertEqual(pending_tolerance["state"], "awaiting_answer")
        self.assertEqual(pending_tolerance["question"]["field"], "tolerance")
        self.assertEqual(pending_tolerance["question"]["target"], 40)
        self.assertEqual(pending_tolerance["comparisons"], [])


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
        with TestClient(create_app(directory, directory / "workspace.sqlite3")) as client:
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


class ServerSeparationTests(unittest.TestCase):
    def test_swagger_uses_the_backend_openapi_contract(self):
        directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        with TestClient(create_app(directory, directory / "workspace.sqlite3")) as client:
            docs = client.get("/docs")
            self.assertEqual(docs.status_code, 200)
            self.assertIn("SwaggerUIBundle", docs.text)
            self.assertIn("/openapi.json", docs.text)
            spec = client.get("/openapi.json").json()
            self.assertIn("post", spec["paths"]["/api/conversations/{cid}/messages"])
            paths = spec["paths"]
            for path, operations in paths.items():
                for operation in operations.values():
                    with self.subTest(path=path, operation=operation["operationId"]):
                        self.assertEqual(len(operation["tags"]), 1)
                        if "204" in operation["responses"]:
                            self.assertNotIn("content", operation["responses"]["204"])
                        else:
                            success = operation["responses"]["200"]["content"]["application/json"]["schema"]
                            self.assertIn("$ref", success)
                        if "422" in operation["responses"]:
                            self.assertEqual(
                                operation["responses"]["422"]["content"]["application/json"]["schema"],
                                {"$ref": "#/components/schemas/ErrorResponse"},
                            )

            message = paths["/api/conversations/{cid}/messages"]["post"]
            self.assertTrue({"404", "409", "422", "502", "503"} <= message["responses"].keys())
            expected_required = {
                "candidate": {"request_id", "expected_revision", "recipe_id", "recipe_version"},
                "confirmation": {"request_id", "expected_revision"},
                "evaluation": {"request_id", "expected_revision", "recipe_id", "recipe_version"},
            }
            for action, required in expected_required.items():
                command = paths[f"/api/comparisons/{{cid}}/{action}"]["post"]
                schema = command["requestBody"]["content"]["application/json"]["schema"]
                name = schema["$ref"].rsplit("/", 1)[-1]
                self.assertEqual(set(spec["components"]["schemas"][name]["required"]), required)
            self.assertIn("204", paths["/api/conversations/{cid}"]["delete"]["responses"])
            self.assertNotIn("/api/comparisons/{cid}/{action}", paths)
            self.assertNotIn("/api/comparisons/{cid}/details/{view}", paths)

    def test_error_contract_covers_routes_domain_and_invalid_request_bodies(self):
        directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        with TestClient(create_app(directory, directory / "workspace.sqlite3")) as client:
            errors = [
                (client.get("/not-a-route"), 404, "not_found"),
                (client.get("/api/comparisons/unknown"), 404, "not_found"),
                (client.get("/api/datasets/unknown"), 404, "dataset_not_found"),
                (client.get("/api/datasets/train"), 404, "artifact_missing"),
                (client.post("/api/comparisons/unknown/candidate", json={
                    "request_id": "select", "expected_revision": 1,
                }), 422, "invalid_request"),
            ]
            for response, status, code in errors:
                with self.subTest(url=response.url, code=code):
                    self.assertEqual(response.status_code, status)
                    self.assertEqual(response.json()["error"]["code"], code)
                    self.assertTrue(response.json()["error"]["message"])
            self.assertEqual(errors[-1][0].json()["error"]["field"], "recipe_id")


    def test_fastapi_serves_json_and_handles_cross_origin_workspace_commands(self):
        directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        origin = "http://127.0.0.1:4188"
        app = create_app(directory, directory / "workspace.sqlite3", frontend_origins=[origin])
        with TestClient(app) as client:
            for path in ("/", "/workspace", "/components/catalog.json", "/api/ui-library"):
                with self.subTest(path=path):
                    self.assertEqual(client.get(path).status_code, 404)

            path = "/api/settings/providers"
            preflight = {"Access-Control-Request-Method": "PUT", "Access-Control-Request-Headers": "content-type"}
            allowed = client.options(path, headers={**preflight, "Origin": origin})
            self.assertEqual(allowed.status_code, 200)
            self.assertEqual(allowed.headers["access-control-allow-origin"], origin)
            blocked = client.options(path, headers={**preflight, "Origin": "http://untrusted.example"})
            self.assertEqual(blocked.status_code, 400)
            self.assertNotIn("access-control-allow-origin", blocked.headers)
            delete_preflight = client.options("/api/conversations/example", headers={
                "Origin": origin, "Access-Control-Request-Method": "DELETE",
            })
            self.assertEqual(delete_preflight.status_code, 200)
            self.assertIn("DELETE", delete_preflight.headers["access-control-allow-methods"])
            read = client.get(path, headers={"Origin": origin})
            self.assertEqual(read.status_code, 200)
            self.assertEqual(read.headers["access-control-allow-origin"], origin)
