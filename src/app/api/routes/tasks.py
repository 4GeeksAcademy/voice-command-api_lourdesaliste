from fastapi import APIRouter

from src.app.schemas.voice import Task, TaskCreate, TaskReplace, TaskUpdate
from src.app.services.task_service import (
    create,
    delete,
    get_all,
    get_by_id,
    replace,
    update,
)

router = APIRouter(prefix="/tasks", tags=["tasks"])


@router.get("", response_model=list[Task])
def get_tasks() -> list[Task]:
    return get_all()


@router.get("/{task_id}", response_model=Task)
def get_task(task_id: int) -> Task:
    return get_by_id(task_id)


@router.post("", response_model=Task, status_code=201)
def create_task(payload: TaskCreate) -> Task:
    return create(payload)


@router.put("/{task_id}", response_model=Task)
def replace_task(task_id: int, payload: TaskReplace) -> Task:
    return replace(task_id, payload)


@router.patch("/{task_id}", response_model=Task)
def update_task(task_id: int, payload: TaskUpdate) -> Task:
    return update(task_id, payload)


@router.delete("/{task_id}")
def delete_task(task_id: int) -> dict[str, str]:
    task = delete(task_id)
    return {"message": f"Task with id {task['id']} deleted successfully"}
