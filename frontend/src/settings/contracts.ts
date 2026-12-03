/** Model-selection data exchanged with FastAPI and exposed to the chat composer. */
export interface ModelRef {
  provider_id: string;
  model_id: string;
}

export interface Endpoint {
  type: "local" | "inhouse";
  protocol: "openai_compatible";
  base_url: string;
  auth_ref: string | null;
}

export interface Provider extends Endpoint {
  provider_id: string;
  enabled_models: string[];
}

export interface Settings {
  providers: Provider[];
  default_model: ModelRef | null;
  revision: number;
}

interface ComposerModels {
  choices: { ref: ModelRef; label: string }[];
  defaultModel: ModelRef | null;
}

interface SettingsPage {
  open(): Promise<void> | void;
  close(): void;
  composerModels?(): ComposerModels;
  ready?: Promise<void>;
}

declare global {
  interface WindowEventMap {
    "recipeforge:models": Event;
  }
  interface Window {
    recipeforgeSettings: SettingsPage;
    recipeforgeShowModels(available: boolean): void;
  }
}
