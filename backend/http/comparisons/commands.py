"""Validate comparison mutation commands."""

from pydantic import Field

from backend.http.conversations.commands import Command


class ComparisonCommand(Command):
    expected_revision: int = Field(ge=1)
    recipe_id: str | None = None
    recipe_version: str | None = None
