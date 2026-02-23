# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

---

## Commands

### Python (agent + API)

```bash
# Setup
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# Run agent (LiveKit worker)
python -m server.agent start

# Run REST API
uvicorn server.api:app --reload --host 0.0.0.0 --port 8000
```

### Frontend

```bash
cd frontend
bun install
bun dev          # dev server at :5173, proxies /api → localhost:8000
bun build        # production build (bakes VITE_API_URL + VITE_LIVEKIT_URL into the bundle)
```

### Telegram bot

```bash
cd telegram
bun install
bun src/index.ts          # production
bun --watch src/index.ts  # dev with reload
```

### Docker

```bash
cp .env.example .env
# edit .env — at minimum set LIVEKIT_URL, LIVEKIT_API_KEY, LIVEKIT_API_SECRET, OPENAI_API_KEY

docker compose build           # first build: 10–20 min (compiles whisper.cpp)
docker compose up              # online mode
docker compose --profile offline up   # offline mode (adds llama service)
docker compose up --build -d   # rebuild + restart in background
docker compose logs -f agent   # tail agent logs
```

### External dependencies (local mode only)

```bash
# whisper-server must be running before the agent starts
whisper-server -m models/ggml-large-q5_0.bin --host 0.0.0.0 --port 8080

# llama-server (offline mode only)
llama-server -m models/model.gguf --host 0.0.0.0 --port 8081 --ctx-size 4096
```

### Playwright (after pip install)

```bash
playwright install chromium
```

---

## Architecture

This is a multi-process personal AI assistant. The components are loosely coupled through HTTP and WebRTC.

### Request flows

**Voice call:**
```
Browser mic → LiveKit room (WebRTC)
  → agent: Silero VAD segments speech
    → WhisperSTT: buffers PCM → resample 48k→16k → WAV → POST whisper.cpp :8080/inference
      → build_llm() [online/mistral/offline]
        → PiperTTS: text written to Piper stdin → raw PCM at 22050Hz → 20ms AudioFrames
          → LiveKit → browser speaker
```

**Text chat / Telegram:**
```
POST /api/chat  →  LightRAGMemory.get_context() [LightRAG hybrid query]
                →  LLM (direct OpenAI SDK call, not LiveKit plugin)
                →  LightRAGMemory.add_message() [PostgreSQL + background LightRAG insert]
```

### Python package (`server/`)

| File | Purpose |
|------|---------|
| `agent.py` | `PersonalAgent(Agent)` + `entrypoint()` wired to LiveKit `AgentSession` |
| `api.py` | FastAPI app — `/api/chat`, `/api/history`, `/api/voice/token`, `/api/ingest`, `/api/transcribe`, `/api/telegram/message` |
| `config.py` | All configuration via env vars; single `config` singleton (`Config` dataclass) |
| `llm.py` | `build_llm()` factory returning LiveKit LLM plugin; `LlamaLLM` for offline SSE streaming |
| `stt.py` | `WhisperSTT` — LiveKit STT plugin; resamples via `audioop.ratecv`, POSTs WAV to whisper.cpp |
| `tts.py` | `PiperTTS` — persistent Piper subprocess; `interrupt()` sends SIGTERM for barge-in |
| `vad.py` | Thin wrapper: `silero.VAD.load()` |
| `state_machine.py` | `StateMachine` with IDLE→LISTENING→THINKING→SPEAKING→INTERRUPTED transitions |
| `memory.py` | `LightRAGMemory` (PostgreSQL + LightRAG graph); `ConversationMemory` (in-memory deque fallback) |
| `tools/registry.py` | `get_all_tools()` — returns builtin tools + MCP tools |
| `tools/system.py` | `get_current_datetime`, `web_search` (DuckDuckGo), `calculate` (safe AST eval) |
| `tools/browser.py` | `browse_url`, `extract_page_data` — lazy-init Playwright Chromium singleton |
| `tools/mcp_client.py` | Connects to MCP servers from `MCP_SERVER_URLS`; tries LiveKit MCP client then falls back to `mcp` package |
| `ingestion/pipeline.py` | `ingest_file()` (PDF/TXT/MD), `ingest_url()` — feeds LightRAG via `rag.ainsert()` |

### LiveKit SDK version

Uses **v1.x `AgentSession` API** — `AgentSession(stt=, llm=, tts=, vad=)` + `Agent` subclass with `on_user_turn_completed` / `on_agent_turn_completed` hooks. Do **not** use `VoicePipelineAgent` (v0.x API).

### LLM modes

`build_llm()` in `server/llm.py` returns different objects based on `MODE`:
- `online` → `livekit.plugins.openai.LLM`
- `mistral` → same plugin pointed at `https://api.mistral.ai/v1` with `MISTRAL_API_KEY`
- `offline` → `LlamaLLM` (custom class calling `LLAMA_URL/v1/chat/completions` via SSE)

The `/api/chat` endpoint bypasses the LiveKit plugin and calls `openai.AsyncOpenAI` directly.

### Memory architecture

`LightRAGMemory` maintains two stores:
1. **PostgreSQL** (`conversation_messages` table) — structured history, queried by `/api/history`
2. **LightRAG** — graph-based knowledge store (pgvector + Apache AGE); `ainsert()` runs as a background `asyncio.Task`; `aquery(mode="hybrid")` retrieves context before LLM calls

Falls back to in-memory `deque` if PostgreSQL/LightRAG are unavailable. The `ConversationMemory` class is a retained alias used by the voice agent.

### Audio constants (critical)

- LiveKit input: **48000 Hz** — `WhisperSTT` resamples to 16000 Hz via `audioop.ratecv`
- Piper output: **22050 Hz**, 16-bit LE mono, 20ms frames (441 samples × 2 bytes = 882 bytes/frame)
- Changing the Piper voice model may require updating `PIPER_SAMPLE_RATE` in `tts.py`

### Frontend (`frontend/`)

React + Vite + Tailwind. Key files:
- `src/lib/api.ts` — typed wrappers for all API endpoints (`sendChat`, `getVoiceToken`, `getHistory`, `clearHistory`)
- `src/App.tsx` — main UI: sidebar sessions, chat window, voice via `@livekit/components-react`

`VITE_API_URL` and `VITE_LIVEKIT_URL` are **baked into the JS bundle at build time** — changing them after build requires a rebuild.

### Telegram (`telegram/`)

Bun + Grammy.js. `src/index.ts` runs two servers:
1. Grammy polling bot — handles `/start`, `/clear`, text messages, voice messages
2. `Bun.serve` HTTP on `:8001` — receives `POST /push` from Python backend to send replies back to Telegram

Voice messages: downloads OGG from Telegram → POST to `/api/transcribe` → text sent to `/api/telegram/message`.

### Docker services

The `agent` and `api` services use the **same Docker image** (`Dockerfile.agent`), differing only in their `CMD`. Both mount `./models:/app/models:ro` and the `lightrag_data` named volume.

`WHISPER_URL` and `LLAMA_URL` are overridden inside `docker-compose.yml` to use container hostnames — do not set these manually for Docker deployments.

### Configuration

All config lives in `server/config.py` as a `Config` dataclass. Add new env vars there. The `config` singleton is imported directly — no dependency injection.
