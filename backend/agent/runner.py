"""Run a bounded Open Responses tool loop for one user message."""

import json
from typing import Callable

from backend.errors import ProviderError
from backend.agent.tools import TOOLS, ToolContext, tool_definitions


def message_content(item: dict) -> list:
    content = item.get("content")
    if not isinstance(content, list):
        raise ProviderError()
    return content


def respond(
    create_response: Callable[[dict], dict],
    model: str,
    messages: list[dict],
    tools: ToolContext,
    instructions: str,
) -> str:
    registry = {tool.name: tool for tool in TOOLS}
    context = [{"type": "message", **message} for message in messages]
    calls_made = 0
    seen_calls = set()
    for _ in range(6):
        response = create_response({
            "model": model,
            "instructions": instructions,
            "input": list(context),
            "tools": tool_definitions(),
            "tool_choice": "auto",
            "parallel_tool_calls": False,
            "stream": False,
            "store": False,
        })
        items = response.get("output")
        if response.get("status") != "completed" or not isinstance(items, list) or any(
            not isinstance(item, dict) for item in items
        ):
            raise ProviderError()
        calls = [item for item in items if item.get("type") == "function_call"]
        if not calls:
            parts = [
                part["text"]
                for item in items if item.get("type") == "message"
                for part in message_content(item)
                if isinstance(part, dict) and part.get("type") == "output_text"
                and isinstance(part.get("text"), str)
            ]
            if parts:
                return "\n".join(parts)
            raise ProviderError()
        calls_made += len(calls)
        if calls_made > 5:
            break
        # Replay usable items with each tool result in the same request; response storage is disabled.
        outputs = []
        for call in calls:
            name, call_id, arguments = (call.get(field) for field in ("name", "call_id", "arguments"))
            if not all(isinstance(value, str) for value in (name, call_id, arguments)) or call_id in seen_calls:
                raise ProviderError()
            seen_calls.add(call_id)
            context.append({"type": "function_call", "name": name, "call_id": call_id, "arguments": arguments})
            tool = registry.get(name)
            if tool is None:
                raise ProviderError()
            output = tool.execute(tools, arguments)
            if tools.pending_question and not tools.comparisons:
                return tools.pending_question.prompt
            outputs.append({
                "type": "function_call_output",
                "call_id": call_id,
                "output": json.dumps(output, ensure_ascii=False, allow_nan=False),
            })
        context.extend(outputs)
    raise ProviderError()
