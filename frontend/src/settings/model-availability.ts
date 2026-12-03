import { byId } from "../shared/dom";

window.recipeforgeShowModels = (available: boolean) => {
  byId("models").hidden = !available;
  byId("settings-models-empty").hidden = available;
};
