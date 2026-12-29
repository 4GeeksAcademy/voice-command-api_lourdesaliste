from fastapi import APIRouter
from starlette.status import HTTP_502_BAD_GATEWAY

from src.app.schemas.voice import InstructionPayload, InstructionRequest
from src.app.services.groq_client import (
    GroqConnectionError,
    InstructionError,
    resolve_instruction,
)
from src.app.services.task_service import execute_instruction

router = APIRouter(tags=["instruction"])


@router.post("/instruction", response_model=InstructionPayload)
async def route_instruction(
    payload: InstructionRequest,
) -> InstructionPayload:
    """Receive a natural-language instruction and return the parsed CRUD payload.

    The endpoint goes through the full Groq resolve pipeline so the caller
    can inspect *which* operation would be executed without actually
    performing it.  For the combined transcribe+execute flow use
    ``POST /transcribe`` instead.
    """
    try:
        return await resolve_instruction(payload.transcription)
    except GroqConnectionError as exc:
        from fastapi import HTTPException

        raise HTTPException(
            status_code=HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc
    except InstructionError as exc:
        from fastapi import HTTPException

        raise HTTPException(
            status_code=422,
            detail=str(exc),
        ) from exc


@router.post(
    "/instruction/execute",
    response_model=dict,
    summary="Resolve instruction and execute the CRUD operation",
)
async def route_instruction_execute(
    payload: InstructionRequest,
) -> dict:
    """Resolve a natural-language instruction and immediately execute it.

    Combines the Groq interpretation step with the actual CRUD action
    in a single call.  Useful for workflows that want the ``result``
    without a separate ``POST /instruction`` + manual CRUD call.
    """
    try:
        instruction = await resolve_instruction(payload.transcription)
    except GroqConnectionError as exc:
        from fastapi import HTTPException

        raise HTTPException(
            status_code=HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc
    except InstructionError as exc:
        from fastapi import HTTPException

        raise HTTPException(
            status_code=422,
            detail=str(exc),
        ) from exc

    try:
        result = execute_instruction(instruction)
    except Exception as exc:
        from fastapi import HTTPException

        raise HTTPException(
            status_code=422,
            detail=str(exc),
        ) from exc

    return {
        "instruction": instruction.model_dump(),
        "result": result,
    }
