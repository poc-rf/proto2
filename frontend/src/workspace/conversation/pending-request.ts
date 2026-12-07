import type { ChatRecord, MessageCommand, RecipeRef, ScenarioRef } from "./contracts";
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
  return isRecord(value) && typeof value.scenario_id === "string" && typeof value.scenario_version === "string";
}

function hasValidSelection(value: unknown) {
  return value == null || (isRecord(value) &&
    (value.train == null || isScenarioRef(value.train)) &&
    (value.test == null || isScenarioRef(value.test)));
}

function isPendingCommand(value: unknown): value is MessageCommand {
  if (
    !isRecord(value) ||
    typeof value.request_id !== "string" ||
    typeof value.expected_revision !== "number" ||
    !Number.isSafeInteger(value.expected_revision)
  )
    return false;
  if (value.kind === "example") return hasValidSelection(value.dataset_selection);
  if (value.kind === "answer") return typeof value.question_id === "string" && "value" in value;
  return (
    value.kind === "text" &&
    typeof value.text === "string" &&
    Array.isArray(value.attachments) &&
    value.attachments.every(isRecipeRef) &&
    (value.model_ref === undefined || isModelRef(value.model_ref)) &&
    hasValidSelection(value.dataset_selection)
  );
}

export function readPendingRequest(serialized: string | null): MessageCommand | null {
  if (!serialized) return null;
  const value: unknown = JSON.parse(serialized);
  return isPendingCommand(value) ? value : null;
}


function pendingKey(conversationId: string) {
  return "recipeforge.pending." + conversationId;
}

export function persistPendingRequest(conversationId: string | null | undefined, body?: MessageCommand) {
  if (!conversationId) return;
  try {
    const key = pendingKey(conversationId);
    if (body) sessionStorage.setItem(key, JSON.stringify(body));
    else sessionStorage.removeItem(key);
  } catch {
    // Network retries still work in memory when tab storage is unavailable.
  }
}

export function recoverPendingRequest(record: ChatRecord): MessageCommand | null {
  let body: MessageCommand | null;
  try {
    body = readPendingRequest(sessionStorage.getItem(pendingKey(record.conversation_id)));
  } catch {
    return null;
  }
  if (!body || body.expected_revision === undefined) return null;

  const confirmation = record.confirmation_request;
  const result = record.comparisons?.some(item => item.comparison_request_id === record.comparison_request_id);
  const waitingForResult =
    record.revision === body.expected_revision + 1 &&
    ((record.state === "ready" && record.comparison_input?.agent_tool && !result) ||
      (confirmation?.request_id === body.request_id &&
        record.comparisons?.some(item => item.comparison_id === confirmation.comparison_id && item.state === "proposed")));

  if (record.revision === body.expected_revision || waitingForResult) return body;
  persistPendingRequest(record.conversation_id);
  return null;
}
