"""Render the pending question captured by the conversation workflow."""

from backend.a2ui import surfaces
from backend.agent.questions import pending_field


def present(conversation: dict) -> dict:
    identifier = conversation.get("question_id")
    if identifier is None:
        return conversation
    field = pending_field(conversation)
    label = "공차 적용" if field == "tolerance" else "목표 적용"
    return {
        **conversation,
        "question": {**(conversation.get("question") or {}), "field": field},
        "a2ui_messages": surfaces.surface(
            identifier,
            [{
                "id": "input", "component": "TextField", "label": conversation["message"],
                "variant": "number", "value": {"@path": f"/{field}"},
            }, *surfaces.button(identifier, "submit", label, value=field)],
            {field: ""},
        ),
    }
