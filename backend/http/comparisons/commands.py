"""Validate comparison mutation commands."""

from pydantic import Field

from backend.http.conversations.commands import Command, RecipeRef


class ConfirmRecommendation(Command):
    expected_revision: int = Field(ge=1)


class SelectComparisonRecipe(ConfirmRecommendation, RecipeRef):
    pass
