"""FastAPI REST layer — serves the frontend and Telegram bridge.

Run with:
    uvicorn server.api:app --host 0.0.0.0 --port 8000
"""

import logging
import time
from datetime import datetime, timezone
from typing import Optional

import httpx
from dotenv import load_dotenv

load_dotenv()

from fastapi import FastAPI, HTTPException, UploadFile, File, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from .config import config
from .llm import build_llm
from .memory import LightRAGMemory, get_history as _get_db_history

logger = logging.getLogger(__name__)

app = FastAPI(title="Personal AI Assistant API", version="1.0.0")

# ── CORS ──────────────────────────────────────────────────────────────────────
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://localhost:5173",  # Vite dev
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Request / response models ─────────────────────────────────────────────────

class ChatRequest(BaseModel):
    message: str
    session_id: str = "default"


class ChatResponse(BaseModel):
    reply: str
    session_id: str


class VoiceTokenRequest(BaseModel):
    room_name: str
    participant_name: str


class VoiceTokenResponse(BaseModel):
    token: str
    url: str


class TelegramMessageRequest(BaseModel):
    chat_id: int
    message: str
    session_id: Optional[str] = None


class PushRequest(BaseModel):
    chat_id: int
    message: str


# ── Per-session LightRAGMemory instances ─────────────────────────────────────
_memory_instances: dict[str, LightRAGMemory] = {}


def _get_memory(session_id: str) -> LightRAGMemory:
    if session_id not in _memory_instances:
        _memory_instances[session_id] = LightRAGMemory(session_id=session_id)
    return _memory_instances[session_id]


# ── Helpers ───────────────────────────────────────────────────────────────────

async def push_telegram_message(chat_id: int, message: str) -> None:
    """Send a push notification via the Telegram service."""
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            await client.post(
                f"{config.telegram_push_url}/push",
                json={"chat_id": chat_id, "message": message},
            )
    except Exception as exc:
        logger.warning("Failed to push Telegram message to %d: %s", chat_id, exc)


def _generate_livekit_token(room_name: str, participant_name: str) -> str:
    """Generate a LiveKit JWT for a participant."""
    try:
        from livekit.api import AccessToken, VideoGrants  # type: ignore

        token = (
            AccessToken(config.livekit_api_key, config.livekit_api_secret)
            .with_identity(participant_name)
            .with_name(participant_name)
            .with_grants(VideoGrants(room_join=True, room=room_name))
            .to_jwt()
        )
        return token
    except ImportError:
        raise HTTPException(
            status_code=500,
            detail="livekit-api package not installed. Add livekit-api>=0.7.0 to requirements.txt",
        )


# ── Endpoints ─────────────────────────────────────────────────────────────────

@app.get("/api/health")
async def health():
    return {"status": "ok", "timestamp": datetime.now(timezone.utc).isoformat()}


@app.post("/api/chat", response_model=ChatResponse)
async def chat(req: ChatRequest):
    """Text chat endpoint — uses LLM with LightRAG context retrieval."""
    memory = _get_memory(req.session_id)

    # Retrieve relevant context from LightRAG
    memory_context = await memory.get_context(req.message)

    system_content = (
        "You are a helpful personal AI assistant. "
        f"Current date: {datetime.now(timezone.utc).strftime('%Y-%m-%d')}."
    )
    if memory_context:
        system_content += f"\n\n{memory_context}"

    # Build messages list for LLM
    messages = [{"role": "system", "content": system_content}]
    messages.extend(memory.get_recent_messages()[-20:])
    messages.append({"role": "user", "content": req.message})

    # Call LLM directly via OpenAI SDK
    try:
        import openai  # type: ignore

        client = openai.AsyncOpenAI(api_key=config.openai_api_key)
        completion = await client.chat.completions.create(
            model=config.openai_model,
            messages=messages,  # type: ignore[arg-type]
            max_tokens=1024,
        )
        reply = completion.choices[0].message.content or ""
    except Exception as exc:
        logger.error("LLM error in /api/chat: %s", exc)
        raise HTTPException(status_code=502, detail=f"LLM error: {exc}")

    # Persist to memory (PostgreSQL + LightRAG)
    await memory.add_message("user", req.message)
    await memory.add_message("assistant", reply)

    return ChatResponse(reply=reply, session_id=req.session_id)


@app.get("/api/history")
async def get_history(session_id: str = "default", limit: int = 50):
    """Return conversation history for a session (from PostgreSQL)."""
    messages = await _get_db_history(session_id, limit)
    # Fall back to in-memory if no DB records
    if not messages:
        memory = _get_memory(session_id)
        messages = memory.get_recent_messages()
    return {"session_id": session_id, "messages": messages}


@app.delete("/api/history/{session_id}")
async def delete_history(session_id: str):
    """Clear conversation history for a session."""
    _memory_instances.pop(session_id, None)
    # Also delete from PostgreSQL if available
    try:
        from .memory import _get_pg_pool

        pool = await _get_pg_pool()
        if pool:
            async with pool.acquire() as conn:
                await conn.execute(
                    "DELETE FROM conversation_messages WHERE session_id = $1", session_id
                )
    except Exception as exc:
        logger.warning("Failed to delete DB history for %s: %s", session_id, exc)
    return {"status": "cleared", "session_id": session_id}


@app.post("/api/voice/token", response_model=VoiceTokenResponse)
async def voice_token(req: VoiceTokenRequest):
    """Generate a LiveKit JWT for a frontend participant."""
    token = _generate_livekit_token(req.room_name, req.participant_name)
    return VoiceTokenResponse(token=token, url=config.livekit_url)


@app.post("/api/telegram/message")
async def telegram_message(req: TelegramMessageRequest, background_tasks: BackgroundTasks):
    """Internal endpoint: receives messages from the Grammy bot, processes them, replies."""
    session_id = req.session_id or f"telegram_{req.chat_id}"
    chat_req = ChatRequest(message=req.message, session_id=session_id)

    try:
        result = await chat(chat_req)
        reply = result.reply
    except HTTPException as exc:
        reply = f"Sorry, I encountered an error: {exc.detail}"

    # Push reply back to Telegram
    background_tasks.add_task(push_telegram_message, req.chat_id, reply)
    return {"status": "queued", "session_id": session_id}


@app.post("/api/transcribe")
async def transcribe(file: UploadFile = File(...)):
    """Transcribe an audio file using whisper.cpp."""
    try:
        audio_bytes = await file.read()
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.post(
                f"{config.whisper_url}/inference",
                files={"file": (file.filename or "audio.wav", audio_bytes, file.content_type or "audio/wav")},
                data={"response_format": "json"},
            )
            resp.raise_for_status()
            data = resp.json()
        return {"text": data.get("text", "").strip()}
    except Exception as exc:
        logger.error("Transcription error: %s", exc)
        raise HTTPException(status_code=502, detail=f"Transcription error: {exc}")


@app.post("/api/ingest")
async def ingest(background_tasks: BackgroundTasks, url: Optional[str] = None, file: Optional[UploadFile] = File(None)):
    """Ingest a document (URL or file) into the knowledge base (Phase 3)."""
    from .ingestion.pipeline import ingest_file, ingest_url  # type: ignore

    if url:
        background_tasks.add_task(ingest_url, url)
        return {"status": "queued", "source": url}
    if file:
        import tempfile, os

        contents = await file.read()
        suffix = os.path.splitext(file.filename or "")[1] or ".bin"
        tmp = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)
        tmp.write(contents)
        tmp.close()
        background_tasks.add_task(ingest_file, tmp.name)
        return {"status": "queued", "source": file.filename}
    raise HTTPException(status_code=400, detail="Provide either a 'url' query param or a file upload.")
