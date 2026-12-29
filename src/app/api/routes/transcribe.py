from fastapi import APIRouter, HTTPException, Request, UploadFile
from groq import AsyncGroq
from starlette.status import HTTP_502_BAD_GATEWAY

from src.app.core.config import get_settings
from src.app.schemas.voice import (
    InstructionPayload,
    TranscribeFlowResponse,
)
from src.app.services.groq_client import (
    GroqConnectionError,
    InstructionError,
    resolve_instruction,
)
from src.app.services.task_service import execute_instruction
from src.app.utils.language import normalize_transcription_language

router = APIRouter(tags=["transcribe"])


@router.get("/")
async def healthcheck() -> dict[str, str]:
    return {"status": "ok"}


@router.post("/transcribe", response_model=TranscribeFlowResponse)
async def transcribe_and_run_flow(request: Request) -> TranscribeFlowResponse:
    """Transcribe audio (multipart) or read text (JSON), resolve the
    instruction via Groq, and execute the CRUD operation.

    Two input modes
    ----------------
    - **multipart/form-data** with field ``file`` (audio) and optional
      ``language`` (ISO 639-1 code).  Audio is transcribed with
      Groq Whisper (whisper-large-v3-turbo).
    - **application/json** with body ``{"transcription": "..."}``.
      The text is used directly.

    Returns
    -------
    ``TranscribeFlowResponse`` with ``transcription``, ``instruction``,
    and ``result``.
    """
    settings = get_settings()

    # --- Detect content type & get transcription text ---
    content_type = request.headers.get("content-type", "")

    if content_type.startswith("multipart/form-data"):
        # Audio flow -----------------------------------------------------------
        form = await request.form()
        file_part = form.get("file")
        if file_part is None or not isinstance(file_part, UploadFile):
            raise HTTPException(400, "Missing 'file' field in multipart form.")

        audio_bytes = await file_part.read()
        if not audio_bytes:
            raise HTTPException(400, "Uploaded audio file is empty.")

        lang_raw = form.get("language")
        lang = normalize_transcription_language(lang_raw) if lang_raw else None

        try:
            groq = AsyncGroq(api_key=settings.groq_api_key)
            transcription_kwargs: dict = {
                "file": (file_part.filename or "audio.webm", audio_bytes),
                "model": settings.groq_transcription_model,
            }
            if lang:
                transcription_kwargs["language"] = lang

            transcript = await groq.audio.transcriptions.create(**transcription_kwargs)  # type: ignore[arg-type]
            user_text = transcript.text.strip()
        except Exception as exc:
            raise HTTPException(
                status_code=HTTP_502_BAD_GATEWAY,
                detail=f"Groq transcription failed: {exc}",
            ) from exc

        if not user_text:
            raise HTTPException(422, "Transcription produced empty text.")

    elif content_type.startswith("application/json"):
        # Manual text flow -----------------------------------------------------
        body = await request.json()
        if not isinstance(body, dict):
            raise HTTPException(400, "JSON body must be an object.")
        user_text = (body.get("transcription") or "").strip()
        if not user_text:
            raise HTTPException(422, "'transcription' field is empty or missing.")
    else:
        raise HTTPException(
            415,
            "Unsupported content type. Use multipart/form-data (audio) "
            "or application/json (text).",
        )

    # --- Resolve instruction via Groq LLM ---
    try:
        instruction: InstructionPayload = await resolve_instruction(user_text)
    except GroqConnectionError as exc:
        raise HTTPException(
            status_code=HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc
    except InstructionError as exc:
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        ) from exc

    # --- Execute the CRUD operation ---
    try:
        result = execute_instruction(instruction)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        ) from exc

    return TranscribeFlowResponse(
        transcription=user_text,
        instruction=instruction,
        result=result,
    )
