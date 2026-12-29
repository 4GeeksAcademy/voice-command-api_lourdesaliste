"""Groq LLM client for semantic instruction routing.

Uses Structured Outputs (json_schema, strict=True) to force the model
to return a valid JSON object with endpoint, method, and params keys.
"""

from __future__ import annotations

import json
from json import JSONDecodeError
from typing import Any, ClassVar

from groq import AsyncGroq
from pydantic import BaseModel, Field, ValidationError

from src.app.core.config import get_settings
from src.app.schemas.voice import (
    InstructionPayload,
    TaskCreate,
    TaskReplace,
    TaskUpdate,
)

# ---------------------------------------------------------------------------
# Custom exceptions
# ---------------------------------------------------------------------------


class GroqConnectionError(ConnectionError):
    """Groq API communication failure (network, timeout, rate limit, HTTP error)."""


class InstructionError(ValueError):
    """The LLM response could not be interpreted as a valid instruction."""


# ---------------------------------------------------------------------------
# Schema for Structured Outputs (strict mode)
# ---------------------------------------------------------------------------


class InstructionSchema(BaseModel):
    """JSON schema enforced by Groq Structured Outputs (strict=True).

    The model MUST return exactly these keys with the correct types.
    """

    endpoint: str = Field(
        ...,
        pattern=r"^/(tasks|tasks/\{task_id\})$",
        description="Target API path: '/tasks' or '/tasks/{task_id}'",
    )
    method: str = Field(
        ...,
        pattern=r"^(GET|POST|PUT|PATCH|DELETE)$",
        description="HTTP method for the operation",
    )
    params: dict[str, Any] = Field(
        default_factory=dict,
        description="Parameters for the operation (task_id, title, done, …)",
    )


def _build_instruction_json_schema() -> dict[str, Any]:
    """Return a JSON schema for Groq Structured Outputs strict mode.

    We build ``params`` manually so that ALL fields are optional yet
    ``additionalProperties`` is false — required by Groq strict mode.
    """
    base = InstructionSchema.model_json_schema()

    # Groq strict mode requires:
    #   - additionalProperties: false on ALL objects
    #   - required array MUST list EVERY property declared in the object
    #     (nullable fields are fine as long as they are listed in required)
    base["additionalProperties"] = False
    base["required"] = ["endpoint", "method", "params"]

    base["properties"]["params"] = {
        "type": "object",
        "description": "Parameters for the operation (task_id, title, done, …)",
        "additionalProperties": False,
        "required": ["task_id", "title", "done"],
        "properties": {
            "task_id": {
                "anyOf": [{"type": "integer"}, {"type": "null"}],
                "default": None,
                "description": "Task numeric ID",
            },
            "title": {
                "anyOf": [{"type": "string"}, {"type": "null"}],
                "default": None,
                "description": "Task title",
            },
            "done": {
                "anyOf": [{"type": "boolean"}, {"type": "null"}],
                "default": None,
                "description": "Completion status",
            },
        },
    }

    return base


# ---------------------------------------------------------------------------
# System prompt
# ---------------------------------------------------------------------------

SYSTEM_PROMPT = """\
You are a task router for a task-management voice API. \
Given a user command, respond with ONLY a JSON object containing exactly:
- "endpoint": the API path
- "method": the HTTP method
- "params": an object with the parameters

Allowed operations:

1. "GET /tasks" — list all tasks. params: {}
2. "GET /tasks/{task_id}" — get a single task by numeric id. params: {"task_id": <integer>}
3. "POST /tasks" — create a task. params: {"title": "<text>"}. Optionally: "done": true/false.
4. "PUT /tasks/{task_id}" — replace a task entirely. params: {"task_id": <integer>, "title": "<text>", "done": true/false}
5. "PATCH /tasks/{task_id}" — partially update a task. params: {"task_id": <integer>} plus at least one of "title" and/or "done"
6. "DELETE /tasks/{task_id}" — delete a task. params: {"task_id": <integer>}

Rules:
- NEVER include extra keys beyond those listed for the operation.
- For {task_id}, use the actual integer id value (e.g. 3, not the literal string).
- For PATCH, include "task_id" plus only the fields to change.
- For PUT, always include "title", "done", and "task_id".
- For POST, "done" is optional (defaults to false).

Examples:
User: "show all tasks"
Response: {"endpoint": "/tasks", "method": "GET", "params": {}}

User: "show task 3"
Response: {"endpoint": "/tasks/{task_id}", "method": "GET", "params": {"task_id": 3}}

User: "add buy groceries"
Response: {"endpoint": "/tasks", "method": "POST", "params": {"title": "buy groceries"}}

User: "mark task 3 done"
Response: {"endpoint": "/tasks/{task_id}", "method": "PATCH", "params": {"task_id": 3, "done": true}}

User: "rename task 5 to urgent"
Response: {"endpoint": "/tasks/{task_id}", "method": "PATCH", "params": {"task_id": 5, "title": "urgent"}}

User: "replace task 3 with buy milk done"
Response: {"endpoint": "/tasks/{task_id}", "method": "PUT", "params": {"task_id": 3, "title": "buy milk", "done": true}}

User: "delete task 5"
Response: {"endpoint": "/tasks/{task_id}", "method": "DELETE", "params": {"task_id": 5}}
"""

# ---------------------------------------------------------------------------
# CRUD contract definitions
# ---------------------------------------------------------------------------

# endpoint → allowed HTTP methods
ALLOWED_OPERATIONS: dict[str, set[str]] = {
    "/tasks": {"GET", "POST"},
    "/tasks/{task_id}": {"GET", "PUT", "PATCH", "DELETE"},
}

# (endpoint, method) → allowed key set
ALLOWED_PARAM_KEYS: dict[tuple[str, str], set[str]] = {
    ("/tasks", "GET"): set(),
    ("/tasks/{task_id}", "GET"): {"task_id"},
    ("/tasks", "POST"): {"title", "done"},
    ("/tasks/{task_id}", "PUT"): {"task_id", "title", "done"},
    ("/tasks/{task_id}", "PATCH"): {"task_id", "title", "done"},
    ("/tasks/{task_id}", "DELETE"): {"task_id"},
}

# (endpoint, method) → Pydantic schema for body params (task_id excluded)
BODY_PARAM_SCHEMAS: dict[tuple[str, str], type[BaseModel]] = {
    ("/tasks", "POST"): TaskCreate,
    ("/tasks/{task_id}", "PUT"): TaskReplace,
    ("/tasks/{task_id}", "PATCH"): TaskUpdate,
}

# Operations that require at least one extra field beyond task_id
REQUIRE_EXTRA_PARAM: set[tuple[str, str]] = {
    ("/tasks/{task_id}", "PATCH"),
}


# ---------------------------------------------------------------------------
# Semantic validation
# ---------------------------------------------------------------------------


def _validate_instruction(
    endpoint: str,
    method: str,
    params: dict[str, Any],
) -> InstructionPayload:
    """Validate that the instruction matches a real CRUD operation.

    Raises ``InstructionError`` on any violation.
    """
    method_upper = method.upper()
    key = (endpoint, method_upper)

    # 1. Endpoint known
    if endpoint not in ALLOWED_OPERATIONS:
        raise InstructionError(
            f"Endpoint {endpoint!r} is not supported. "
            f"Allowed: {sorted(ALLOWED_OPERATIONS)}",
        )

    # 2. Method allowed on this endpoint
    if method_upper not in ALLOWED_OPERATIONS[endpoint]:
        raise InstructionError(
            f"Method {method_upper!r} is not allowed on endpoint {endpoint!r}. "
            f"Allowed: {sorted(ALLOWED_OPERATIONS[endpoint])}",
        )

    # 3. task_id validation for path-param endpoints
    if "{task_id}" in endpoint:
        tid = params.get("task_id")
        if tid is None:
            raise InstructionError(
                f"Missing required parameter 'task_id' for {endpoint}.",
            )
        # bool is a subclass of int in Python; reject True/False
        if isinstance(tid, bool) or not isinstance(tid, int) or tid < 1:
            raise InstructionError(
                f"'task_id' must be a positive integer, got "
                f"{type(tid).__name__}({tid!r}).",
            )

    # 4. Reject extra keys not in the allowed set
    if key in ALLOWED_PARAM_KEYS:
        allowed_keys = ALLOWED_PARAM_KEYS[key]
        extra = set(params) - allowed_keys
        if extra:
            raise InstructionError(
                f"Unexpected parameter(s): {sorted(extra)}. "
                f"Allowed for {method_upper} {endpoint}: {sorted(allowed_keys)}.",
            )

    # 5. PATCH requires at least one of title / done
    if key in REQUIRE_EXTRA_PARAM:
        body_fields = ALLOWED_PARAM_KEYS[key] - {"task_id"}
        if not (body_fields & set(params)):
            raise InstructionError(
                f"PATCH on {endpoint} requires at least one of "
                f"{sorted(body_fields)}.",
            )

    # 6. Validate body params against the Pydantic schema (excluding task_id)
    if key in BODY_PARAM_SCHEMAS:
        schema_cls = BODY_PARAM_SCHEMAS[key]
        body_params = {k: v for k, v in params.items() if k != "task_id"}
        try:
            schema_cls(**body_params)
        except ValidationError as exc:
            raise InstructionError(
                f"Invalid parameters: {exc.errors(include_input=False, include_url=False)}",
            ) from exc

    return InstructionPayload(endpoint=endpoint, method=method_upper, params=params)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


async def resolve_instruction(transcription: str) -> InstructionPayload:
    """Send *transcription* to Groq and return a validated ``InstructionPayload``.

    Raises
    ------
    GroqConnectionError
        If the Groq API cannot be reached or returns an HTTP error.
    InstructionError
        If the response is empty, is not valid JSON, or fails semantic
        validation against the CRUD contract.
    """
    settings = get_settings()
    client = AsyncGroq(api_key=settings.groq_api_key)

    try:
        response = await client.chat.completions.create(
            model=settings.groq_model,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": transcription},
            ],
            response_format={
                "type": "json_schema",
                "json_schema": {
                    "name": "instruction",
                    "strict": True,
                    "schema": _build_instruction_json_schema(),
                },
            },
            temperature=0.1,
        )
    except Exception as exc:
        raise GroqConnectionError(f"Groq API call failed: {exc}") from exc

    content = response.choices[0].message.content
    if not content:
        raise InstructionError("Groq returned empty response content.")

    # With strict Structured Outputs this should always be valid JSON,
    # but we keep a defensive parse anyway.
    try:
        data = json.loads(content)
    except JSONDecodeError as exc:
        raise InstructionError(
            f"Groq returned invalid JSON: {exc}. Content: {content[:200]}",
        ) from exc

    if not isinstance(data, dict):
        raise InstructionError(
            f"Groq response is not a JSON object, got {type(data).__name__}.",
        )

    endpoint = data.get("endpoint", "")
    method = data.get("method", "")
    params = data.get("params", {})

    if not isinstance(endpoint, str) or not endpoint:
        raise InstructionError("Missing or empty 'endpoint' in Groq response.")
    if not isinstance(method, str) or not method:
        raise InstructionError("Missing or empty 'method' in Groq response.")
    if not isinstance(params, dict):
        raise InstructionError(
            f"'params' must be a JSON object, got {type(params).__name__}.",
        )

    # Filter out None values from InstructionParams so that downstream
    # validation treats absent keys correctly.
    clean_params: dict[str, Any] = {k: v for k, v in params.items() if v is not None}

    return _validate_instruction(endpoint, method, clean_params)