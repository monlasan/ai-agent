# Voice Agent

A production-ready, low-latency, streaming voice assistant for macOS Apple Silicon (M1/M2, 16 GB RAM).

**Pipeline:** Microphone → Silero VAD → whisper.cpp STT → LLM (OpenAI / llama.cpp) → Piper TTS → LiveKit

**Target latency:** < 1.2s end-to-end

---

## Features

- Streaming STT via whisper.cpp (Metal-accelerated)
- Streaming LLM tokens (OpenAI online, llama.cpp offline)
- Streaming TTS via Piper (persistent subprocess, raw PCM output)
- Barge-in / interruption (stop speaking mid-sentence)
- Short-term conversation memory (rolling context window)
- Fully offline mode (`MODE=offline`)
- Docker deployment with health checks
- Node.js alternative implementation

---

## Prerequisites

### Models

Download models into `models/`:

```bash
mkdir -p models

# whisper.cpp model (large-q5_0 recommended for M1)
curl -L -o models/ggml-large-q5_0.bin \
  "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-large-q5_0.bin"

# Piper voice model
curl -L -o models/en_US-lessac-medium.onnx \
  "https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/lessac/medium/en_US-lessac-medium.onnx"
curl -L -o models/en_US-lessac-medium.onnx.json \
  "https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/lessac/medium/en_US-lessac-medium.onnx.json"

# llama.cpp model (offline mode only, e.g. Mistral 7B Q4)
# curl -L -o models/model.gguf "https://..."
```

### Binaries

- **whisper.cpp server**: Build from [ggml-org/whisper.cpp](https://github.com/ggml-org/whisper.cpp) with `-DWHISPER_BUILD_SERVER=ON`
- **Piper**: Download pre-built binary from [rhasspy/piper](https://github.com/rhasspy/piper/releases) or [OHF-Voice/piper1-gpl](https://github.com/OHF-Voice/piper1-gpl)
- **llama.cpp server** (offline only): Build from [ggml-org/llama.cpp](https://github.com/ggml-org/llama.cpp)
- **LiveKit server** (dev): `brew install livekit && livekit-server --dev`

---

## Quick Start (Python)

```bash
# 1. Create virtualenv
python3 -m venv .venv && source .venv/bin/activate

# 2. Install dependencies
pip install -r requirements.txt

# 3. Configure environment
cp .env.example .env
# Edit .env: set OPENAI_API_KEY, LIVEKIT_URL, PIPER_BINARY path, etc.

# 4. Start whisper.cpp server (in a separate terminal)
./whisper-server -m models/ggml-large-q5_0.bin --host 0.0.0.0 --port 8080

# 5. Start LiveKit dev server (in a separate terminal)
livekit-server --dev

# 6. Start the agent
python -m server.agent start
```

### Offline Mode

```bash
# Start llama.cpp server (in a separate terminal)
./llama-server -m models/model.gguf --host 0.0.0.0 --port 8081

# Set MODE=offline in .env, then start agent normally
MODE=offline python -m server.agent start
```

---

## Quick Start (Node.js)

```bash
npm install
cp .env.example .env
# Edit .env as above
node node/agent.js
```

---

## Docker Deployment

```bash
# Online mode (whisper + agent)
docker-compose up

# Offline mode (whisper + agent + llama)
docker-compose --profile offline up

# Build only
docker-compose build
```

---

## Architecture

```
server/
├── agent.py         Main entrypoint — AgentSession + lifecycle
├── config.py        Environment-variable configuration
├── state_machine.py IDLE → LISTENING → THINKING → SPEAKING → INTERRUPTED
├── memory.py        Rolling conversation memory (deque, JSON persistence)
├── stt.py           WhisperSTT — buffers audio → POST WAV to whisper.cpp
├── tts.py           PiperTTS — persistent subprocess, --output-raw PCM streaming
├── llm.py           LLM factory: OpenAI (online) | llama.cpp SSE (offline)
└── vad.py           VAD factory: livekit.plugins.silero

node/
├── agent.js         Node.js agent (event-driven, same pipeline)
├── memory.js        Conversation memory
└── audio.js         PCM utilities (WAV wrapping, frame splitting)

docker/
├── Dockerfile.whisper   Multi-stage: build + slim runtime
├── Dockerfile.agent     Python 3.11 agent
└── Dockerfile.llama     Optional offline LLM server
```

---

## Latency Budget

| Stage        | Target    |
|--------------|-----------|
| VAD          | < 10 ms   |
| STT          | 400–800 ms|
| LLM (1st token)| < 400 ms |
| TTS (1st audio)| < 200 ms |
| **Total**    | **< 1.2 s** |

---

## Configuration

All settings use environment variables (see `.env.example`):

| Variable | Default | Description |
|----------|---------|-------------|
| `MODE` | `online` | `online` (OpenAI) or `offline` (llama.cpp) |
| `LIVEKIT_URL` | `ws://localhost:7880` | LiveKit server WebSocket URL |
| `OPENAI_API_KEY` | — | OpenAI API key (online mode) |
| `LLM_MODEL` | `gpt-4o-mini` | OpenAI model name |
| `WHISPER_URL` | `http://localhost:8080` | whisper.cpp server URL |
| `PIPER_BINARY` | `piper` | Path to piper binary |
| `PIPER_MODEL` | `models/en_US-lessac-medium.onnx` | Piper voice model |
| `LLAMA_URL` | `http://localhost:8081` | llama.cpp server URL (offline) |
| `MAX_CONTEXT` | `4096` | Approximate context token budget |
| `SILENCE_THRESHOLD_MS` | `400` | VAD end-of-speech silence threshold |

---

## Barge-In

When a user speaks while the agent is responding:

1. Silero VAD detects speech onset
2. `AgentSession` (Python) / state machine (Node.js) detects `SPEAKING` state
3. Piper process is sent `SIGTERM` → audio output stops immediately
4. Active LLM stream is cancelled
5. State transitions `SPEAKING → INTERRUPTED → LISTENING`
6. New speech capture begins
