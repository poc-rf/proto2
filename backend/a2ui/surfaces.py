"""Build the A2UI messages used by comparison choices and source details."""

CATALOG = "https://a2ui.org/specification/v1_0/catalogs/basic/catalog.json"


def surface(identifier: str, components: list[dict], data: dict | None = None) -> list[dict]:
    return [
        {"version": "1.0", "createSurface": {"surfaceId": identifier, "catalogId": CATALOG}},
        {
            "version": "1.0",
            "updateDataModel": {"surfaceId": identifier, "path": "/", "value": data or {}},
        },
        {
            "version": "1.0",
            "updateComponents": {
                "surfaceId": identifier,
                "components": [
                    {"id": "root", "component": "Column", "children": [
                        value["id"] for value in components if not value["id"].endswith("_label")
                    ]},
                    *components,
                ],
            },
        },
    ]


def text(identifier: str, value: str) -> dict:
    return {"id": identifier, "component": "Text", "text": value}


def picker(identifier: str, label: str, values: list[str]) -> dict:
    return {
        "id": identifier, "component": "ChoicePicker", "variant": "mutuallyExclusive",
        "displayStyle": "checkbox", "filterable": len(values) > 6, "label": label,
        "options": [{"label": item, "value": f"option:{i}"} for i, item in enumerate(values)],
        "value": {"@path": f"/{identifier}"},
    }


def button(identifier: str, command: str, label: str, **bindings: str) -> list[dict]:
    return [
        text(f"{command}_label", label),
        {
            "id": command, "component": "Button", "child": f"{command}_label",
            "variant": "primary" if command in {"candidate", "confirm_recommendation"} else "default",
            "action": {"event": {"name": "answer", "context": {
                "question_id": identifier, "command": command,
                **{key: {"@path": f"/{path}"} for key, path in bindings.items()},
            }}},
        },
    ]
