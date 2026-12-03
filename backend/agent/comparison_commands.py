"""Apply a revisioned comparison command and record its replay atomically."""

from collections.abc import Callable

from backend.agent.comparisons import ComparisonWorkflow, reference, timestamp
from backend.errors import WorkspaceError
from backend.ports import WorkspaceStore


def verify_revision(comparison: dict, revision: int):
    if comparison["revision"] != revision:
        raise WorkspaceError(409, "stale_revision", "비교 결과가 변경됐습니다. 다시 조회하세요.")


def apply_command(
    store: WorkspaceStore, select_workflow: Callable[[dict], ComparisonWorkflow], cid: str, action: str, body: dict,
) -> dict:
    scope = f"comparison:{cid}:{action}"
    with store.transaction(write=True) as records:
        if replay := records.replay(scope, body):
            return replay["response"]
        comparison = records.require("comparison", cid)
        verify_revision(comparison, body["expected_revision"])
        expected = {"candidate": "ranked", "confirmation": "proposed", "evaluation": "fixed"}[action]
        if comparison["state"] != expected:
            raise WorkspaceError(409, "invalid_state", "현재 비교 상태에서 실행할 수 없는 작업입니다.")
        workflow = select_workflow(comparison)
        if action == "candidate":
            updated = workflow.propose(comparison, reference(body))
        elif action == "confirmation":
            updated = workflow.confirm(comparison)
        else:
            test_recipe = reference(body)
            if test_recipe not in comparison["test_refs"]:
                raise WorkspaceError(422, "test_invalid", "현재 비교의 Test 레시피를 선택하세요.")
            updated = workflow.evaluate({**comparison, "test_recipe": test_recipe})
        updated["revision"] += 1
        updated["updated_at"] = timestamp()
        records.put("comparison", cid, updated)
        conversation = records.require("conversation", updated["conversation_id"])
        for item in conversation["comparisons"]:
            if item["comparison_id"] == cid:
                item.update(state=updated["state"], updated_at=updated["updated_at"])
        records.put("conversation", conversation["conversation_id"], conversation)
        records.remember(scope, body, response=updated)
        return updated
