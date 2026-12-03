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

export interface PreviewSettings {
  provider: "local" | "internal";
  address: string;
  models: string[];
  base: string;
}

export interface PreviewModelChange {
  providerChanged: boolean;
}

interface ComposerModels {
  choices: { ref: ModelRef; label: string }[];
  defaultModel: ModelRef | null;
}

interface SettingsPage {
  open(): Promise<void> | void;
  close(): void;
  current?(): PreviewSettings;
  composerModels?(): ComposerModels;
  ready?: Promise<void>;
}

declare global {
  interface WindowEventMap {
    "recipeforge:preview-models": CustomEvent<PreviewModelChange>;
    "recipeforge:models": Event;
  }
  interface Window {
    recipeforgeSettings: SettingsPage;
    recipeforgeSettingsNavigation: {
      enter(): void;
      showServer(): void;
      setModelsAvailable(available: boolean): void;
    };
  }
}
