import type { SurfaceMessage } from "../../a2ui-runtime";
import type { RecipeTable, RecipeVersion, SheetComparison } from "../evaluation/types";
import type { ModelRef } from "../../settings/contracts";

export type RecipeRef = RecipeVersion;
export interface ScenarioRef {
  scenario_id: string;
  scenario_version: string;
}
export interface DatasetSelection {
  train?: ScenarioRef | null;
  test?: ScenarioRef | null;
}
export interface ReplyBlock {
  text: string;
  type?: string;
}
export interface Activity {
  interpretation_summary?: string;
  reasoning_summary?: string;
  reasoning_content?: string;
  reasoning_truncated?: boolean;
  duration_ms?: number;
  prompt_tokens?: number;
  completion_tokens?: number;
  reasoning_tokens?: number;
  finish_reason?: string;
}
export interface ExecutionStep {
  label: string;
  input_summary?: string;
  output_summary?: string;
}
export interface MessageResult {
  comparison_reply?: ReplyBlock[];
  execution_steps?: ExecutionStep[];
  updated_at?: string;
}
interface ComparisonLink {
  comparison_id?: string;
  comparison_request_id?: string;
}
export interface ChatMessage extends ComparisonLink, MessageResult {
  role: "user" | "assistant" | "agent";
  text?: string;
  created_at?: string;
  comparison_updated_at?: string;
  model_ref?: ModelRef | null;
  attachments?: RecipeRef[];
  activity?: Activity;
  reference_a2ui_messages?: SurfaceMessage[];
}
interface ComparisonResponse extends SheetComparison, MessageResult {
  comparison_id: string;
  comparison_request_id?: string;
  conversation_id: string;
  revision: number;
  candidate_a2ui_messages?: SurfaceMessage[];
  evaluation_targets?: RecipeRef[];
  table: RecipeTable;
}
export type ComparisonResult = ComparisonResponse &
  (
    | { state: "manual" }
    | {
        state: "ranked" | "proposed" | "fixed" | "evaluated";
        baseline?: RecipeRef | null;
        eligible: RecipeRef[];
        scores: (RecipeRef & { representative_cd_nm: string; distance_nm: string; rank: number })[];
      }
  );
export interface ConversationSummary {
  conversation_id: string;
  state: "awaiting_input" | "awaiting_answer" | "ready";
  title: string;
}
export interface ChatRecord extends ConversationSummary {
  revision: number;
  messages: ChatMessage[];
  comparisons?: {
    comparison_id: string;
    comparison_request_id?: string;
    state: string;
    updated_at?: string;
  }[];
  question_id?: string | null;
  question?: {
    field?: "target" | "tolerance" | "test";
    target?: number | null;
    tolerance?: number | null;
  } | null;
  message?: string;
  comparison_input?: { agent_tool?: string } | null;
  comparison_request_id?: string | null;
  last_result_request_id?: string | null;
  confirmation_request?: { comparison_id: string; request_id: string } | null;
  reference_scope?: ScenarioRef | null;
  dataset_selection?: DatasetSelection | null;
  reference_a2ui_messages?: SurfaceMessage[];
  a2ui_messages?: SurfaceMessage[];
}
interface CommandIdentity {
  request_id: string;
  expected_revision?: number;
}
export type MessageCommand = CommandIdentity &
  (
    | {
        kind: "text";
        text: string;
        attachments: RecipeRef[];
        model_ref?: ModelRef;
        dataset_selection?: DatasetSelection;
      }
    | { kind: "example"; dataset_selection?: DatasetSelection }
    | { kind: "answer"; question_id: string; value: unknown }
  );
export interface ChatTurn {
  body: MessageCommand;
  controller: AbortController;
  cid: string | null;
  cancelling: boolean;
  draftEdited: boolean;
  scope: string | null;
  tookDraft: boolean;
  bubble: HTMLElement | null;
  progress: HTMLElement | null;
  hasBlocks?: boolean;
  reply?: HTMLElement;
}
export interface ChatSession {
  text: string;
  attachments: RecipeRef[];
  refs: RecipeRef[];
  scope: string | null;
  pending: MessageCommand | null;
  turn: ChatTurn | null;
  error: string;
  retry: (() => void) | null;
  failedExample: HTMLElement | null;
  model: string | null;
  record: ChatRecord | null;
  localId?: string;
  localTitle?: string;
  createRequest?: string;
  datasets?: DatasetSelection | null;
  comparisonPending?: ChatRecord | null;
}
declare global {
  interface Window {
    recipeforgeChat: {
      focus(trigger?: Element | null): void;
      showResult?(result: ComparisonResult): boolean;
      active?(): ChatRecord | null;
    };
  }
}
