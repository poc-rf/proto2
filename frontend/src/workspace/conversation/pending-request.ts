import type { DatasetSelection, MessageCommand, RecipeRef, ScenarioRef } from "./contracts";
import type { ModelRef } from "../../settings/contracts";

function isRecord(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

function isRecipeRef(value: unknown): value is RecipeRef {
  return isRecord(value) && typeof value.recipe_id === "string" && typeof value.recipe_version === "string";
}

function isModelRef(value: unknown): value is ModelRef {
  return isRecord(value) && typeof value.provider_id === "string" && typeof value.model_id === "string";
}

function isScenarioRef(value: unknown): value is ScenarioRef {
  return (
    isRecord(value) && typeof value.scenario_id === "string" && typeof value.scenario_version === "string"
  );
}

function isSelection(value: unknown): value is DatasetSelection {
  return isRecord(value) && isScenarioRef(value.train) && isScenarioRef(value.test);
}

function isPendingCommand(value: unknown): value is MessageCommand {
  if (
    !isRecord(value) ||
    typeof value.request_id !== "string" ||
    typeof value.expected_revision !== "number" ||
    !Number.isSafeInteger(value.expected_revision)
  )
    return false;
  if (value.kind === "answer") return typeof value.question_id === "string" && "value" in value;
  return (
    value.kind === "text" &&
    typeof value.text === "string" &&
    Array.isArray(value.attachments) &&
    value.attachments.every(isRecipeRef) &&
    (value.model_ref === undefined || isModelRef(value.model_ref)) &&
    (value.dataset_selection === undefined || isSelection(value.dataset_selection))
  );
}

export function readPendingRequest(serialized: string | null): MessageCommand | null {
  if (!serialized) return null;
  const value: unknown = JSON.parse(serialized);
  return isPendingCommand(value) ? value : null;
}
