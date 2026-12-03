/** CSV cells retain their original spelling. Null represents an absent parameter. */
export type SheetValue = string | null;
export type SheetRow = [string, ...SheetValue[]];
export type MatchStatus = "within" | "outside" | "unavailable";

export interface LotScore {
  matched: number;
  total: number;
  percent: number | null;
  unavailable: number;
}
export interface CdReading {
  value?: string | number | null;
  unit?: "normalized" | "nm";
  source: "synthetic" | "assumed" | "provided" | "unavailable";
  source_ref?: string;
  generator_version?: string;
  reason?: string;
}
export interface SheetOptions {
  labels?: string[];
  emptyColumns?: number;
  sources?: string[];
  cds?: (CdReading | null | undefined)[];
  evaluation?: boolean;
  showCD?: boolean;
  predictionOnly?: boolean;
  matches?: MatchStatus[][];
  scores?: LotScore[];
  testRecipeId?: string;
}
export interface RecipeVersion {
  recipe_id: string;
  recipe_version: string;
}
export interface TableColumn {
  role: string;
  method?: string;
  provenance?: { source_ref?: string };
  seed_recipe?: RecipeVersion;
  recipe_id?: string;
  recipe_version?: string;
  lot?: number;
  source_lot?: number;
  cd_nm?: CdReading;
}
export interface TableCell {
  raw_value: string;
  source_record?: number;
}
export interface RecipeTable {
  columns: TableColumn[];
  rows: { parameter_key: string; cells: (TableCell | null)[] }[];
  matches?: MatchStatus[][];
  scores?: LotScore[];
}
export interface PredictionRef {
  kind?: string;
  provenance?: { source_ref?: string };
  recipe_id?: string;
  recipe_version?: string;
  cd_nm?: CdReading;
}
export interface SheetComparison {
  state: string;
  agent_tool?: string | null;
  table?: RecipeTable;
  evaluation?: RecipeTable | null;
  candidate?: RecipeVersion | null;
  prediction_snapshot?: PredictionRef | null;
  test_recipe?: RecipeVersion | null;
}

declare global {
  interface HTMLElementEventMap {
    "recipeforge:grid-view": CustomEvent<{ total: number; visible: number }>;
  }
}
