"""Render the pending question captured by the conversation workflow."""

from backend.a2ui import surfaces


def present(conversation: dict) -> dict:
    identifier = conversation.get("question_id")
    if identifier is None:
        return conversation
    return {
        **conversation,
        "a2ui_messages": surfaces.surface(
            identifier,
            [{
                "id": "input", "component": "TextField", "label": conversation["message"],
                "variant": "number", "value": {"@path": "/goal"},
            }, *surfaces.button(identifier, "submit", "목표 적용", value="goal")],
            {"goal": ""},
        ),
    }
