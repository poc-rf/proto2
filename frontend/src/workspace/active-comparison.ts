import type { ChatRecord, ComparisonResult } from "./conversation/contracts";

let conversationId: string | undefined;
let requestId: string | undefined;
let comparisonId: string | undefined;
let current: ComparisonResult | null = null;
const listeners: ((result: ComparisonResult | null) => void)[] = [];

function publish(result: ComparisonResult | null) {
  if (current === result) return;
  current = result;
  for (const listener of listeners) listener(result);
}

const activeComparison = {
  get current() {
    return current;
  },
  selectConversation(record: ChatRecord | null) {
    let nextRequest = record?.comparison_request_id || record?.last_result_request_id || undefined;
    let nextComparison: string | undefined;
    if (record && !record.question_id) {
      const matches = (item: { comparison_id?: string; comparison_request_id?: string }) =>
        Boolean(item.comparison_id && (!nextRequest || item.comparison_request_id === nextRequest));
      const saved =
        record.messages.findLast(matches) ||
        record.comparisons
          ?.filter(matches)
          .sort((a, b) => (b.updated_at || "").localeCompare(a.updated_at || ""))[0];
      nextComparison = saved?.comparison_id;
      nextRequest ||= saved?.comparison_request_id;
    }
    const changed =
      conversationId !== record?.conversation_id ||
      requestId !== nextRequest ||
      comparisonId !== nextComparison;
    conversationId = record?.conversation_id;
    requestId = nextRequest;
    comparisonId = nextComparison;
    if (changed) publish(null);
    return nextComparison;
  },
  accept(result: ComparisonResult) {
    if (
      !result ||
      !comparisonId ||
      result.comparison_id !== comparisonId ||
      result.conversation_id !== conversationId ||
      (requestId && result.comparison_request_id && result.comparison_request_id !== requestId) ||
      !Number.isInteger(result.revision) ||
      (current && result.revision <= current.revision)
    )
      return false;
    publish(result);
    return true;
  },
  subscribe(listener: (result: ComparisonResult | null) => void) {
    listeners.push(listener);
    listener(current);
  },
};

window.recipeforgeActiveComparison = activeComparison;

declare global {
  interface Window {
    recipeforgeActiveComparison: typeof activeComparison;
  }
}
