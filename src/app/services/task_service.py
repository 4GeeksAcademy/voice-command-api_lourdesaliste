"""In-memory task CRUD service.

All mutations happen on a single module-level ``list[dict]`` that is lost
when the server restarts.
"""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException
from starlette.status import (
    HTTP_404_NOT_FOUND,
    HTTP_422_UNPROCESSABLE_ENTITY,
)

from src.app.schemas.voice import (
    InstructionPayload,
    TaskCreate,
    TaskReplace,
    TaskUpdate,
)

# ---------------------------------------------------------------------------
# In-memory store
# ---------------------------------------------------------------------------

_tasks: list[dict[str, Any]] = []
_next_id: int = 1


# ---------------------------------------------------------------------------
# CRUD helpers
# ---------------------------------------------------------------------------


def get_all() -> list[dict[str, Any]]:
    """Return all tasks."""
    return list(_tasks)


def get_by_id(task_id: int) -> dict[str, Any]:
    """Return a single task or raise ``HTTPException(404)``."""
    for task in _tasks:
        if task["id"] == task_id:
            return task
    raise HTTPException(HTTP_404_NOT_FOUND, f"Task {task_id} not found.")


def create(payload: TaskCreate) -> dict[str, Any]:
    """Create a new task and return it."""
    global _next_id  # noqa: PLW0603
    task: dict[str, Any] = {
        "id": _next_id,
        "title": payload.title,
        "done": payload.done,
    }
    _next_id += 1
    _tasks.append(task)
    return task


def replace(task_id: int, payload: TaskReplace) -> dict[str, Any]:
    """Fully replace an existing task and return it.

    Raises ``HTTPException(404)`` if *task_id* does not exist.
    """
    for task in _tasks:
        if task["id"] == task_id:
            task["title"] = payload.title
            task["done"] = payload.done
            return task
    raise HTTPException(HTTP_404_NOT_FOUND, f"Task {task_id} not found.")


def update(task_id: int, payload: TaskUpdate) -> dict[str, Any]:
    """Partially update an existing task and return it.

    Raises ``HTTPException(404)`` if *task_id* does not exist.
    """
    for task in _tasks:
        if task["id"] == task_id:
            if payload.title is not None:
                task["title"] = payload.title
            if payload.done is not None:
                task["done"] = payload.done
            return task
    raise HTTPException(HTTP_404_NOT_FOUND, f"Task {task_id} not found.")


def delete(task_id: int) -> dict[str, Any]:
    """Delete a task and return it.

    Raises ``HTTPException(404)`` if *task_id* does not exist.
    """
    for i, task in enumerate(_tasks):
        if task["id"] == task_id:
            deleted = _tasks.pop(i)
            return deleted
    raise HTTPException(HTTP_404_NOT_FOUND, f"Task {task_id} not found.")


# ---------------------------------------------------------------------------
# Instruction dispatcher
# ---------------------------------------------------------------------------


def execute_instruction(instruction: InstructionPayload) -> Any:
    """Execute the CRUD operation encoded in *instruction* and return the result.

    ``HTTPException`` exceptions raised here will be re-raised by FastAPI as
    standard HTTP error responses (404, 422, etc.).
    """
    endpoint = instruction.endpoint
    method = instruction.method
    params = instruction.params

    # List all tasks
    if endpoint == "/tasks" and method == "GET":
        return {"tasks": get_all(), "count": len(_tasks)}

    # Create task
    if endpoint == "/tasks" and method == "POST":
        body = {k: v for k, v in params.items() if k != "task_id"}
        payload = TaskCreate(**body)
        return create(payload)

    # Extract task_id for path-param endpoints
    task_id = params.get("task_id")
    if task_id is None:
        raise HTTPException(
            HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Missing 'task_id' for {method} {endpoint}.",
        )

    body = {k: v for k, v in params.items() if k != "task_id"}

    # Get single task
    if endpoint == "/tasks/{task_id}" and method == "GET":
        return get_by_id(task_id)

    # Replace task
    if endpoint == "/tasks/{task_id}" and method == "PUT":
        payload = TaskReplace(**body)
        return replace(task_id, payload)

    # Partially update task
    if endpoint == "/tasks/{task_id}" and method == "PATCH":
        payload = TaskUpdate(**body)
        return update(task_id, payload)

    # Delete task
    if endpoint == "/tasks/{task_id}" and method == "DELETE":
        return delete(task_id)

    # Should never reach here if _validate_instruction worked correctly
    raise HTTPException(
        HTTP_422_UNPROCESSABLE_ENTITY,
        detail=f"No handler for {method} {endpoint}.",
    )