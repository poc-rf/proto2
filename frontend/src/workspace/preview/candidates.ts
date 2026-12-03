import type {
  ButtonApi,
  CardApi,
  ChoicePickerApi,
  ColumnApi,
  RowApi,
  TextApi,
} from "@a2ui/web_core/catalogs/basic/v1";
import type { DataBinding, InferredComponentApiSchemaType } from "@a2ui/web_core/v1_0";
import type { AnswerContext } from "../../a2ui-runtime";
import type { PreviewColumn } from "./recipe-data";
type PreviewCatalog = {
  Button: typeof ButtonApi;
  Card: typeof CardApi;
  ChoicePicker: typeof ChoicePickerApi;
  Column: typeof ColumnApi;
  Row: typeof RowApi;
  Text: typeof TextApi;
};
type PreviewComponent = {
  [Name in keyof PreviewCatalog]: { id: string; component: Name } & InferredComponentApiSchemaType<
    PreviewCatalog[Name]
  >;
}[keyof PreviewCatalog];
type Command = "candidate" | "confirm_recommendation" | "sources" | "source" | "back";

export type PreviewView = "rank" | "proposed" | "sources" | "source";
declare global {
  interface Window {
    recipeforgePreviewCandidates(
      host: HTMLElement,
      view: PreviewView,
      prediction: PreviewColumn,
      sourceRecord: number | undefined,
      onAnswer: (context: AnswerContext) => void,
    ): () => void;
  }
}

// The offline design example uses the same A2UI renderer as the served conversation.
window.recipeforgePreviewCandidates = function (host, stage, prediction, sourceRecord, onAnswer) {
  const surfaceId = "preview_" + stage;
  const data: { selected?: string[] } = {};
  const children: string[] = [];
  const components: PreviewComponent[] = [
    { id: "root", component: "Card", child: "body" },
    { id: "body", component: "Column", children },
  ];
  function action(
    command: Command,
    label: string,
    variant: "primary" | "default" = "default",
    record?: DataBinding,
  ) {
    const child = command + "_label";
    const context = { question_id: surfaceId, command, ...(record && { record }) };
    components.push(
      { id: child, component: "Text", text: label },
      {
        id: command,
        component: "Button",
        variant,
        child,
        action: { event: { name: "answer", context } },
        ...(record && { "@checks": [{ condition: { "@call": "required", args: { value: record } } }] }),
      },
    );
  }
  if (stage === "rank") {
    children.push("candidate_name", "distance", "actions");
    components.push(
      { id: "candidate_name", component: "Text", variant: "caption", text: "A · v1" },
      { id: "distance", component: "Text", variant: "caption", text: "가정 CD 40 nm · 목표와 차이 0 nm" },
      { id: "actions", component: "Row", children: ["candidate", "sources"] },
    );
    action("candidate", "추천안 생성", "primary");
    action("sources", "Train 셋 원본 찾기");
  } else if (stage === "proposed") {
    children.push("confirm_recommendation");
    action("confirm_recommendation", "추천 확정", "primary");
  } else if (stage === "sources") {
    children.push("recipe", "parameter", "actions");
    data.selected = [];
    components.push(
      { id: "recipe", component: "Text", variant: "caption", text: "원본 레시피 · A v1" },
      {
        id: "parameter",
        component: "ChoicePicker",
        label: "파라미터",
        variant: "mutuallyExclusive",
        displayStyle: "checkbox",
        value: { "@path": "/selected" },
        options: prediction.records
          .filter((n) => n !== null)
          .map((n) => ({ label: prediction.file.records[n - 1][0], value: String(n) })),
      },
      { id: "actions", component: "Row", children: ["source", "back"] },
    );
    action("source", "원본 보기", "default", { "@path": "/selected/0" });
    action("back", "후보로 돌아가기");
  } else if (stage === "source") {
    if (sourceRecord === undefined || !prediction.records.includes(sourceRecord))
      throw new Error("원본 레코드를 선택하세요.");
    const [name, value] = prediction.file.records[sourceRecord - 1];
    children.push("value", "parameter", "file", "actions");
    components.push(
      { id: "value", component: "Text", variant: "caption", text: value },
      { id: "parameter", component: "Text", variant: "caption", text: "A v1 · lot4 · " + name },
      {
        id: "file",
        component: "Text",
        variant: "caption",
        text: prediction.file.name + " · 원본 " + sourceRecord + "번",
      },
      { id: "actions", component: "Row", children: ["sources", "back"] },
    );
    action("sources", "다른 원본 찾기");
    action("back", "후보로 돌아가기");
  }
  return window.recipeforgeA2ui.mountSurface(
    host,
    [
      {
        version: "1.0",
        createSurface: {
          surfaceId,
          catalogId: "https://a2ui.org/specification/v1_0/catalogs/basic/catalog.json",
        },
      },
      { version: "1.0", updateDataModel: { surfaceId, path: "/", value: data } },
      { version: "1.0", updateComponents: { surfaceId, components } },
    ],
    onAnswer,
  );
};
