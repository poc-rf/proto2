import type { SheetOptions, SheetRow } from "../evaluation/types";
interface PreviewFile {
  name: string;
  records: [parameter: string, value: string][];
}
export interface PreviewColumn {
  file: PreviewFile;
  records: (number | null)[];
}
interface PreviewRecipe {
  prediction: PreviewColumn;
  rows(evaluated: boolean): SheetRow[];
  evaluation: Pick<SheetOptions, "scores" | "matches">;
}
declare global {
  interface Window {
    recipeforgePreviewRecipe: PreviewRecipe;
  }
}

(() => {
  "use strict";
  if (window.recipeforgeRuntime.connected || window.recipeforgeRuntime.datasetView) return;
  // 예시 CSV는 UTF-8, LF 및 parameter,value 헤더를 사용한다.
  const sampleFiles: Record<"A" | "B", PreviewFile> = {
    B: {
      name: "B.csv",
      records: [
        ["dose", "41"],
        ["focus", ""],
        ["dose", "42"],
        ["dose", "44"],
        ["focus", "003"],
        ["dose", "43"],
        ["focus", "002"],
      ],
    },
    A: {
      name: "A.csv",
      records: [
        ["dose", "39"],
        ["focus", "001"],
        ["dose", "40"],
        ["focus", "002"],
        ["dose", "41"],
        ["focus", "002"],
        ["dose", "42"],
        ["focus", "002"],
      ],
    },
  };
  const columns: PreviewColumn[] = [
    { file: sampleFiles.B, records: [1, 2] },
    { file: sampleFiles.B, records: [3, null] },
    { file: sampleFiles.B, records: [4, 5] },
    { file: sampleFiles.B, records: [6, 7] },
    { file: sampleFiles.A, records: [7, 8] },
  ];
  const keys = ["dose", "focus"];
  const previewEvaluation: PreviewRecipe["evaluation"] = {
    matches: [
      ["within", "within", "within", "within"],
      ["unavailable", "unavailable", "outside", "within"],
    ],
    scores: [
      { matched: 1, total: 2, unavailable: 1, percent: 50 },
      { matched: 1, total: 2, unavailable: 1, percent: 50 },
      { matched: 1, total: 2, unavailable: 0, percent: 50 },
      { matched: 2, total: 2, unavailable: 0, percent: 100 },
    ],
  };

  function previewRows(evaluated: boolean): SheetRow[] {
    return keys.map((key, row) => [
      key,
      ...columns.map(({ file, records }, col) => {
        if (!evaluated && col < 4) return null;
        const record = records[row];
        return record === null ? null : file.records[record - 1][1];
      }),
    ]);
  }
  window.recipeforgePreviewRecipe = {
    prediction: columns[4],
    rows: previewRows,
    evaluation: previewEvaluation,
  };
})();
