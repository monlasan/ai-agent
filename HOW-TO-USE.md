# How to Use the Voice Agent

This guide walks you through every step needed to get the voice agent running, from zero to a working voice conversation. It covers three runtimes: **local Python**, **local Node.js**, and **Docker Compose**.

---

## Table of Contents

1. [How It Works (Brief Overview)](#1-how-it-works-brief-overview)
2. [Prerequisites](#2-prerequisites)
3. [Step 1 — Download the Models](#3-step-1--download-the-models)
4. [Step 2 — Install the Binaries](#4-step-2--install-the-binaries)
5. [Step 3 — Set Up a LiveKit Server](#5-step-3--set-up-a-livekit-server)
6. [Runtime A — Local Python Agent](#6-runtime-a--local-python-agent)
7. [Runtime B — Local Node.js Agent](#7-runtime-b--local-nodejs-agent)
8. [Runtime C — Docker Compose](#8-runtime-c--docker-compose)
9. [Offline Mode (No Internet)](#9-offline-mode-no-internet)
10. [Mistral Mode](#10-mistral-mode)
11. [Connecting a Client to Talk to the Agent](#11-connecting-a-client-to-talk-to-the-agent)
12. [Environment Variable Reference](#12-environment-variable-reference)
13. [Troubleshooting](#13-troubleshooting)

---

## 1. How It Works (Brief Overview)

Before diving in, here is what happens when you speak to the agent:

```
Your voice
  → LiveKit (WebRTC transport)
    → Silero VAD (detects when you start/stop speaking)
      → whisper.cpp server (transcribes your speech to text)
        → LLM (OpenAI, Mistral, or llama.cpp — generates a reply)
          → Piper TTS (converts the reply to audio)
            → LiveKit (streams audio back to you)
```

There are three separate processes involved (plus the agent itself):

| Process | What it does | Where it runs |
|---------|-------------|--------------|
| **LiveKit server** | Routes WebRTC audio between you and the agent | Local or cloud |
| **whisper-server** | Transcribes audio to text | Local HTTP server on port 8080 |
| **llama-server** | Runs the LLM locally (offline mode only) | Local HTTP server on port 8081 |
| **The agent** | Orchestrates everything | Python or Node.js process |

In Docker Compose all of these run as containers automatically.

---

## 2. Prerequisites

### Required on all runtimes

- **macOS Apple Silicon (M1/M2/M3)** — the setup is optimised for Metal GPU acceleration
- At least **8 GB of free disk space** for models
- **Git** and **curl** (pre-installed on macOS)
- **Homebrew** — install from [brew.sh](https://brew.sh) if you don't have it

### For local Python

- Python 3.11 or later: `brew install python@3.11`

### For local Node.js

- Node.js 20 or later: `brew install node`

### For Docker Compose

- Docker Desktop for Mac: download from [docker.com](https://www.docker.com/products/docker-desktop/)
- Make sure Docker Desktop is **running** before proceeding

---

## 3. Step 1 — Download the Models

The agent needs three kinds of model files. All of them go into the `models/` folder at the root of this project. **This folder is shared by every runtime** (local and Docker).

```bash
# Create the models folder if it doesn't exist
mkdir -p models
```

### 3a. Whisper model (speech-to-text)

This model is loaded by the whisper.cpp server. The `large-q5_0` variant gives the best quality/speed balance on Apple Silicon.

```bash
curl -L -o models/ggml-large-q5_0.bin \
  "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-large-q5_0.bin"
```

> **Slower machine?** Use the smaller `medium` model instead:
> ```bash
> curl -L -o models/ggml-medium.bin \
>   "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-medium.bin"
> ```
> Then set `WHISPER_MODEL=models/ggml-medium.bin` in your `.env`.

### 3b. Piper voice model (text-to-speech)

Piper needs **two files** for every voice: the model itself (`.onnx`) and a companion config file (`.onnx.json`). Both must be present.

```bash
curl -L -o models/en_US-lessac-medium.onnx \
  "https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/lessac/medium/en_US-lessac-medium.onnx"

curl -L -o models/en_US-lessac-medium.onnx.json \
  "https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/lessac/medium/en_US-lessac-medium.onnx.json"
```

> **Want a different voice?** Browse available voices at [rhasspy/piper-voices](https://huggingface.co/rhasspy/piper-voices). Download the `.onnx` and `.onnx.json` pair for your chosen voice, place them in `models/`, then update `PIPER_MODEL` in your `.env`.

### 3c. LLM model (offline mode only)

You only need this if you want to run **completely without internet** (i.e. `MODE=offline`). Skip this for online mode.

Download any GGUF-format model. Mistral 7B is a good starting point:

```bash
# Example — Mistral 7B Q4_K_M (4.1 GB)
curl -L -o models/model.gguf \
  "https://huggingface.co/TheBloke/Mistral-7B-Instruct-v0.2-GGUF/resolve/main/mistral-7b-instruct-v0.2.Q4_K_M.gguf"
```

> The file must be named `model.gguf` OR you must update the `LLAMA_MODEL` path in `docker-compose.yml` (Docker) or pass `--model` when starting `llama-server` manually.

### What your `models/` folder should look like

```
models/
├── ggml-large-q5_0.bin          ← whisper STT model
├── en_US-lessac-medium.onnx     ← piper TTS model
├── en_US-lessac-medium.onnx.json ← piper TTS config (required!)
└── model.gguf                   ← LLM model (offline mode only)
```

---

## 4. Step 2 — Install the Binaries

> **Docker Compose users: skip this step.** The Dockerfiles build whisper-server and llama-server from source automatically. You only need the Piper binary in Docker is not required either since it runs inside the agent container.

For local runtimes (Python or Node.js), you need two binaries on your machine.

### 4a. whisper-server

```bash
# Clone and build
git clone https://github.com/ggml-org/whisper.cpp
cd whisper.cpp
cmake -B build -DWHISPER_BUILD_SERVER=ON -DWHISPER_METAL=ON
cmake --build build -j$(sysctl -n hw.logicalcpu)

# Copy the server binary to the project root (or anywhere in your PATH)
cp build/bin/whisper-server /usr/local/bin/whisper-server
cd ..
```

Verify it works:
```bash
whisper-server --help
```

### 4b. Piper TTS binary

Download a pre-built binary — no need to compile:

```bash
# macOS ARM (Apple Silicon)
curl -L -o /tmp/piper.tar.gz \
  "https://github.com/rhasspy/piper/releases/download/2023.11.14-2/piper_macos_aarch64.tar.gz"
tar -xzf /tmp/piper.tar.gz -C /tmp
cp /tmp/piper/piper /usr/local/bin/piper
chmod +x /usr/local/bin/piper
```

Verify it works:
```bash
echo "Hello" | piper --model models/en_US-lessac-medium.onnx --output-raw | head -c 100
```
> You should see garbled binary output — that's the raw PCM audio. That means Piper is working.

### 4c. llama-server (offline mode only)

```bash
git clone https://github.com/ggml-org/llama.cpp
cd llama.cpp
cmake -B build -DCMAKE_BUILD_TYPE=Release -DLLAMA_METAL=ON
cmake --build build -j$(sysctl -n hw.logicalcpu)

cp build/bin/llama-server /usr/local/bin/llama-server
cd ..
```

---

## 5. Step 3 — Set Up a LiveKit Server

The agent connects to a LiveKit room to receive your microphone audio and send back the synthesised voice. You need a LiveKit server running.

### Option A — LiveKit Cloud (easiest, requires account)

1. Sign up at [cloud.livekit.io](https://cloud.livekit.io)
2. Create a project — you'll get a WebSocket URL, API key, and API secret
3. Set those values in your `.env`:
   ```
   LIVEKIT_URL=wss://your-project.livekit.cloud
   LIVEKIT_API_KEY=APIxxxxxxxxxx
   LIVEKIT_API_SECRET=your_secret
   ```

### Option B — Local dev server (no account needed)

```bash
# Install
brew install livekit

# Start (uses default credentials: key=devkey, secret=secret)
livekit-server --dev
```

This runs on `ws://localhost:7880`. The default `.env.example` is pre-configured for this.

---

## 6. Runtime A — Local Python Agent

Use this runtime for the best performance on Apple Silicon — Python with Metal-accelerated whisper.cpp.

### 6.1 Create and activate a virtual environment

```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 6.2 Install Python dependencies

```bash
pip install -r requirements.txt
```

This installs LiveKit Agents, Silero VAD (with PyTorch), OpenAI SDK, and aiohttp.

> The first install may take a few minutes because PyTorch is large (~300 MB).

### 6.3 Configure your environment

```bash
cp .env.example .env
```

Open `.env` and fill in the required values:

```dotenv
MODE=online                          # keep as "online" for now
LIVEKIT_URL=ws://localhost:7880      # or your LiveKit Cloud URL
LIVEKIT_API_KEY=devkey
LIVEKIT_API_SECRET=secret

OPENAI_API_KEY=sk-...                # paste your OpenAI key here

PIPER_BINARY=piper                   # or full path: /usr/local/bin/piper
PIPER_MODEL=models/en_US-lessac-medium.onnx

WHISPER_URL=http://localhost:8080
WHISPER_MODEL=models/ggml-large-q5_0.bin
```

Leave everything else at the defaults for now.

### 6.4 Start the services (open separate terminal tabs for each)

**Terminal 1 — LiveKit dev server:**
```bash
livekit-server --dev
```

**Terminal 2 — whisper.cpp server:**
```bash
whisper-server -m models/ggml-large-q5_0.bin --host 0.0.0.0 --port 8080
```
> Wait for the line `server listening at 0.0.0.0:8080` before continuing.

**Terminal 3 — The agent:**
```bash
source .venv/bin/activate
python -m server.agent start
```

You should see output like:
```
INFO [server.agent] Agent starting (mode=online)
INFO [server.vad] Loading Silero VAD
INFO [server.tts] Piper process started (pid=12345)
INFO [server.agent] Session started, generating greeting
```

### 6.5 Connect a client

The agent is running and waiting in the LiveKit room. See [Section 10](#10-connecting-a-client-to-talk-to-the-agent) for how to connect and start talking.

---

## 7. Runtime B — Local Node.js Agent

The Node.js implementation offers the same pipeline as Python. Use it if you prefer JavaScript or want to integrate the agent into a Node.js application.

### 7.1 Install dependencies

```bash
npm install
```

### 7.2 Configure your environment

If you already did this for Python, you can reuse the same `.env` file. Otherwise:

```bash
cp .env.example .env
# Edit .env with your values (same fields as Section 6.3)
```

### 7.3 Start the services

Start LiveKit and whisper-server the same way as in Section 6.4 (Terminals 1 and 2).

**Terminal 3 — Node.js agent:**
```bash
node node/agent.js
```

---

## 8. Runtime C — Docker Compose

Docker Compose runs everything in containers — you don't need to install whisper-server, llama-server, or worry about system dependencies. The `models/` folder on your machine is **mounted into the containers**, so models you download in Step 1 are available automatically.

### How models work in Docker

This is the most common point of confusion:

> The containers do **not** copy models into the image. Instead, your local `models/` folder is mounted as a read-only volume at `/models` inside each container. This means:
> - Models are **not** baked into the image — the image stays small
> - You can swap models by changing files in `models/` and restarting
> - If `models/` is empty or the model file is missing, the container will fail to start

The volume mount is defined in `docker-compose.yml`:
```yaml
volumes:
  - ./models:/models:ro   # your ./models → /models inside the container
```

The model path inside the container is `/models/ggml-large-q5_0.bin`, which is set via environment variable:
```yaml
environment:
  WHISPER_MODEL: /models/ggml-large-q5_0.bin
```

If you downloaded a different whisper model, change that value in `docker-compose.yml` before running.

### 8.1 Create your `.env` file

```bash
cp .env.example .env
```

Edit `.env` and set your keys. Note: **you do not need to set `WHISPER_URL` or `LLAMA_URL`** — Docker Compose overrides those automatically to point to the correct container names (`http://whisper:8080`, `http://llama:8081`).

At minimum, set:
```dotenv
MODE=online
LIVEKIT_URL=wss://your-project.livekit.cloud   # or ws://host.docker.internal:7880 for local LiveKit
LIVEKIT_API_KEY=your_key
LIVEKIT_API_SECRET=your_secret
OPENAI_API_KEY=sk-...
```

> **Local LiveKit with Docker**: If you're running `livekit-server --dev` on your Mac and want Docker containers to reach it, use `ws://host.docker.internal:7880` as the `LIVEKIT_URL`. The special hostname `host.docker.internal` resolves to your Mac from inside Docker containers.

### 8.2 Build the images

This step compiles whisper.cpp and the Python environment. It only needs to run once (or when you change a Dockerfile).

```bash
docker-compose build
```

> This can take **5–15 minutes** on first run because it compiles whisper.cpp from source. Subsequent runs are fast thanks to Docker's layer cache.

### 8.3 Start in online mode (OpenAI LLM)

```bash
docker-compose up
```

Docker Compose will:
1. Start the `whisper` container and wait for its health check to pass
2. Start the `agent` container once whisper is healthy

Watch the logs to confirm everything is running:
```
whisper-1  | server listening at 0.0.0.0:8080
agent-1    | INFO [server.agent] Agent starting (mode=online)
agent-1    | INFO [server.tts] Piper process started
agent-1    | INFO [server.agent] Session started, generating greeting
```

Press `Ctrl+C` to stop, or run in the background with `docker-compose up -d`.

### 8.4 Start in offline mode (llama.cpp LLM)

Offline mode adds the `llama` container (enabled via Docker Compose profiles):

```bash
# First, set MODE=offline in your .env
docker-compose --profile offline up
```

The llama container has a **longer startup time** (up to 60 seconds) because it loads a large model into memory. The agent container waits for it automatically.

### 8.5 Updating the whisper model in Docker

If you want to use a different whisper model:

1. Download the new model into `models/`
2. Edit `docker-compose.yml`, update the `WHISPER_MODEL` environment variable under the `whisper` service:
   ```yaml
   environment:
     WHISPER_MODEL: /models/ggml-medium.bin   # ← change this
   ```
3. Restart:
   ```bash
   docker-compose up --force-recreate whisper
   ```

You do **not** need to rebuild the image — the model is read from the volume at startup.

---

## 9. Offline Mode (No Internet)

Offline mode replaces the OpenAI LLM with a locally running llama.cpp server. Every other component (Silero VAD, whisper.cpp, Piper) already runs locally, so in offline mode **nothing leaves your machine**.

### What changes in offline mode

| Component | Online | Offline |
|-----------|--------|---------|
| LLM | OpenAI API | llama.cpp (`/v1/chat/completions`) |
| STT | whisper.cpp (local) | whisper.cpp (local) — unchanged |
| TTS | Piper (local) | Piper (local) — unchanged |
| VAD | Silero (local) | Silero (local) — unchanged |

### Local Python offline mode

```bash
# Terminal 1 — LiveKit
livekit-server --dev

# Terminal 2 — whisper-server
whisper-server -m models/ggml-large-q5_0.bin --host 0.0.0.0 --port 8080

# Terminal 3 — llama-server
llama-server -m models/model.gguf --host 0.0.0.0 --port 8081 --ctx-size 4096

# Terminal 4 — Agent
MODE=offline python -m server.agent start
```

Or set `MODE=offline` in your `.env` permanently.

### Docker offline mode

```bash
# Ensure MODE=offline is in your .env
docker-compose --profile offline up
```

---

## 10. Mistral Mode

Mistral mode lets you use [Mistral AI](https://mistral.ai) as the LLM instead of OpenAI. Like OpenAI, it is a **cloud API** — no local model download needed, no extra binaries, no GPU required. The Mistral API is OpenAI-compatible, so the agent uses the same code path internally with a different endpoint and key.

### Why Mistral?

- **Cost**: Mistral models are generally cheaper than GPT-4-class models
- **Speed**: Mistral Small and Medium have low latency, well-suited for voice
- **Privacy**: If you prefer not to send data to OpenAI, Mistral is an alternative
- **EU-based**: Mistral is a French company if data residency matters to you

### Available models

| Model name | Speed | Quality | Best for |
|-----------|-------|---------|----------|
| `mistral-small-latest` | Fast | Good | General voice assistant (recommended) |
| `mistral-medium-latest` | Medium | Better | More nuanced conversations |
| `mistral-large-latest` | Slower | Best | Complex reasoning tasks |

### Setup

1. **Get a Mistral API key** — sign up at [console.mistral.ai](https://console.mistral.ai), go to **API Keys**, and create a new key.

2. **Update your `.env`**:

   ```dotenv
   MODE=mistral
   MISTRAL_API_KEY=your-mistral-key-here
   MISTRAL_MODEL=mistral-small-latest
   ```

   You do **not** need `OPENAI_API_KEY` when using Mistral mode.

3. **Start the agent normally** — no other changes needed:

   ```bash
   # Python
   python -m server.agent start

   # Node.js
   node node/agent.js

   # Docker Compose (Mistral is a cloud API — no extra container needed)
   docker-compose up
   ```

   You should see in the logs:
   ```
   INFO [server.agent] Agent starting (mode=mistral)
   INFO [server.llm] LLM mode: mistral (mistral-small-latest)
   ```

> **Note**: Unlike offline mode, Mistral mode still requires an internet connection. It just doesn't require OpenAI.

---

## 11. Connecting a Client to Talk to the Agent

The agent is not a standalone app with a mic icon — it runs as a **worker** listening for LiveKit room connections. You need a **client** that joins the same LiveKit room with a microphone.

### Option A — LiveKit Playground (fastest)

1. Go to [playground.livekit.io](https://playground.livekit.io)
2. Enter your LiveKit server URL, API key, and secret
3. Click **Connect** — the playground will join a room
4. The agent picks up the connection and greets you
5. Start talking

### Option B — LiveKit CLI

```bash
brew install livekit
lk join --url ws://localhost:7880 --api-key devkey --api-secret secret --room my-room --publish-mic
```

This joins the room with your microphone and subscribes to the agent's audio output.

### Option C — Build your own frontend

Use any LiveKit client SDK:
- **Web**: `@livekit/components-react` or `livekit-client`
- **iOS/Android**: LiveKit Swift/Kotlin SDKs
- **Python**: `livekit` package

The agent joins whatever room it is dispatched to. Your frontend and the agent just need to be in the same room on the same LiveKit server.

---

## 12. Environment Variable Reference

Copy `.env.example` to `.env` and edit as needed.

| Variable | Default | Required | Description |
|----------|---------|----------|-------------|
| `MODE` | `online` | Yes | `online` uses OpenAI; `mistral` uses Mistral API; `offline` uses llama.cpp |
| `LIVEKIT_URL` | `ws://localhost:7880` | Yes | LiveKit server WebSocket URL |
| `LIVEKIT_API_KEY` | `devkey` | Yes | LiveKit API key |
| `LIVEKIT_API_SECRET` | `secret` | Yes | LiveKit API secret |
| `OPENAI_API_KEY` | — | Online mode only | Your OpenAI API key |
| `LLM_MODEL` | `gpt-4o-mini` | No | OpenAI model (e.g. `gpt-4o`, `gpt-4o-mini`) |
| `MISTRAL_API_KEY` | — | Mistral mode only | Your Mistral API key (from console.mistral.ai) |
| `MISTRAL_MODEL` | `mistral-small-latest` | No | Mistral model name |
| `WHISPER_URL` | `http://localhost:8080` | No | URL of the whisper.cpp server |
| `WHISPER_MODEL` | `models/ggml-large-q5_0.bin` | No | Path to whisper model file |
| `PIPER_BINARY` | `piper` | No | Path to the Piper binary |
| `PIPER_MODEL` | `models/en_US-lessac-medium.onnx` | No | Path to Piper `.onnx` voice model |
| `LLAMA_URL` | `http://localhost:8081` | Offline mode only | URL of the llama.cpp server |
| `MAX_CONTEXT` | `4096` | No | Max tokens to keep in conversation memory |
| `SILENCE_THRESHOLD_MS` | `400` | No | Milliseconds of silence that triggers end-of-speech |

> **Docker Compose note**: `WHISPER_URL` and `LLAMA_URL` are overridden in `docker-compose.yml` to use container hostnames (`http://whisper:8080`, `http://llama:8081`). You don't need to change these for Docker.

---

## 13. Troubleshooting

### "whisper-server: command not found"

The whisper-server binary is not in your PATH. Either:
- Run it with the full path: `/path/to/whisper.cpp/build/bin/whisper-server`
- Or copy it: `sudo cp build/bin/whisper-server /usr/local/bin/`

### "piper: command not found"

The Piper binary is not in your PATH. Set the full path in `.env`:
```dotenv
PIPER_BINARY=/Users/yourname/Downloads/piper/piper
```

### "Connection refused" when starting the agent

The whisper server isn't running or isn't on port 8080. Make sure you started it and see `server listening at 0.0.0.0:8080` in its output.

### Docker: "service 'whisper' failed to be healthy"

The whisper model file is missing or has the wrong name. Check:
```bash
ls -lh models/
```
The file `ggml-large-q5_0.bin` must exist. If you downloaded a different model, update `WHISPER_MODEL` in `docker-compose.yml`.

### Docker build takes forever / fails

Docker is compiling whisper.cpp from source, which takes a few minutes. If it fails:
- Make sure Docker Desktop has at least 4 GB of memory allocated (Docker Desktop → Settings → Resources)
- Try building with `docker-compose build --no-cache` to rule out a corrupted cache

### The agent starts but doesn't respond

1. Check that a client has joined the LiveKit room (the agent only activates when a participant connects)
2. Check the agent logs for errors related to STT or LLM
3. Verify your `OPENAI_API_KEY` is valid and has credits

### Agent not responding in mistral mode

1. Make sure `MODE=mistral` is set in `.env`
2. Make sure `MISTRAL_API_KEY` is set — get one at [console.mistral.ai](https://console.mistral.ai)
3. Check the agent logs for a line like `LLM mode: mistral (mistral-small-latest)` — if it shows `online` instead, the `.env` file isn't being loaded correctly
4. Mistral mode requires an internet connection; verify you're not running in a network-restricted environment

### Audio sounds choppy or robotic

This is usually a Piper model mismatch. Make sure the `.onnx.json` file is in the same folder as the `.onnx` file and has the same base name.

### Barge-in doesn't work / agent keeps talking over me

The barge-in threshold may need tuning. The `SILENCE_THRESHOLD_MS` variable controls VAD sensitivity. Try lowering it:
```dotenv
SILENCE_THRESHOLD_MS=250
```
