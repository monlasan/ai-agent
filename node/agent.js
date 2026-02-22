"use strict";

/**
 * Node.js voice agent implementation.
 *
 * Pipeline: LiveKit audio → VAD → whisper.cpp STT → OpenAI/llama.cpp LLM → Piper TTS → LiveKit
 *
 * Run with:
 *   node node/agent.js
 *
 * Requires environment variables (see .env.example).
 */

require("dotenv").config({ path: require("path").join(__dirname, "../.env") });

const { spawn } = require("child_process");
const { Readable } = require("stream");
const fetch = (...args) => import("node-fetch").then(({ default: f }) => f(...args));
const FormData = (...args) => import("formdata-node").then(({ FormData: F }) => new F(...args));

const { AudioBuffer, pcmToWav, BYTES_PER_FRAME, SAMPLE_RATE } = require("./audio");
const { ConversationMemory } = require("./memory");

// ---------------------------------------------------------------------------
// Config
// ---------------------------------------------------------------------------
const MODE = process.env.MODE || "online";
const WHISPER_URL = process.env.WHISPER_URL || "http://localhost:8080";
const LLAMA_URL = process.env.LLAMA_URL || "http://localhost:8081";
const OPENAI_API_KEY = process.env.OPENAI_API_KEY || "";
const OPENAI_MODEL = process.env.LLM_MODEL || "gpt-4o-mini";
const MISTRAL_API_KEY = process.env.MISTRAL_API_KEY || "";
const MISTRAL_MODEL = process.env.MISTRAL_MODEL || "mistral-small-latest";
const PIPER_BINARY = process.env.PIPER_BINARY || "piper";
const PIPER_MODEL = process.env.PIPER_MODEL || "models/en_US-lessac-medium.onnx";

// ---------------------------------------------------------------------------
// State
// ---------------------------------------------------------------------------
const State = Object.freeze({
  IDLE: "IDLE",
  LISTENING: "LISTENING",
  THINKING: "THINKING",
  SPEAKING: "SPEAKING",
  INTERRUPTED: "INTERRUPTED",
});

// ---------------------------------------------------------------------------
// STT — whisper.cpp HTTP
// ---------------------------------------------------------------------------
async function transcribe(pcmBuffer) {
  const wavBuffer = pcmToWav(pcmBuffer);

  const { FormData: FD } = await import("formdata-node");
  const { fileFromPath } = await import("formdata-node/file-from-path");
  const { Blob } = await import("buffer");

  const form = new FD();
  const blob = new Blob([wavBuffer], { type: "audio/wav" });
  form.set("file", blob, "audio.wav");
  form.set("response_format", "json");

  const res = await fetch(`${WHISPER_URL}/inference`, {
    method: "POST",
    body: form,
  });
  if (!res.ok) throw new Error(`STT error ${res.status}`);
  const data = await res.json();
  return (data.text || "").trim();
}

// ---------------------------------------------------------------------------
// LLM — OpenAI SDK (online) or llama.cpp HTTP (offline)
// ---------------------------------------------------------------------------
async function* streamLLM(messages, abortSignal) {
  if (MODE === "offline") {
    const res = await fetch(`${LLAMA_URL}/v1/chat/completions`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ model: "local", messages, stream: true, max_tokens: 512 }),
      signal: abortSignal,
    });
    if (!res.ok) throw new Error(`LLM error ${res.status}`);

    for await (const rawLine of res.body) {
      const line = rawLine.toString().trim();
      if (!line.startsWith("data: ")) continue;
      const data = line.slice(6);
      if (data === "[DONE]") return;
      try {
        const chunk = JSON.parse(data);
        const delta = chunk?.choices?.[0]?.delta?.content || "";
        if (delta) yield delta;
      } catch {
        // skip malformed lines
      }
    }
  } else if (MODE === "mistral") {
    const { default: OpenAI } = await import("openai");
    const openai = new OpenAI({
      baseURL: "https://api.mistral.ai/v1",
      apiKey: MISTRAL_API_KEY,
    });
    const stream = await openai.chat.completions.create({
      model: MISTRAL_MODEL,
      messages,
      stream: true,
      max_tokens: 512,
      temperature: 0.6,
    }, { signal: abortSignal });

    for await (const chunk of stream) {
      const delta = chunk.choices?.[0]?.delta?.content || "";
      if (delta) yield delta;
    }
  } else {
    const { default: OpenAI } = await import("openai");
    const openai = new OpenAI({ apiKey: OPENAI_API_KEY });
    const stream = await openai.chat.completions.create({
      model: OPENAI_MODEL,
      messages,
      stream: true,
      max_tokens: 512,
      temperature: 0.6,
    }, { signal: abortSignal });

    for await (const chunk of stream) {
      const delta = chunk.choices?.[0]?.delta?.content || "";
      if (delta) yield delta;
    }
  }
}

// ---------------------------------------------------------------------------
// TTS — Piper subprocess
// ---------------------------------------------------------------------------
class PiperProcess {
  constructor() {
    this._proc = null;
  }

  _start() {
    this._proc = spawn(PIPER_BINARY, ["--model", PIPER_MODEL, "--output-raw"], {
      stdio: ["pipe", "pipe", "ignore"],
    });
    this._proc.on("error", (err) => console.error("Piper error:", err));
    console.log(`[TTS] Piper started (pid=${this._proc.pid})`);
  }

  ensure() {
    if (!this._proc || this._proc.exitCode !== null) {
      this._start();
    }
  }

  /**
   * Synthesize text and return an async iterable of PCM Buffer chunks.
   * @param {string} text
   * @param {AbortSignal} abortSignal
   */
  async *synthesize(text, abortSignal) {
    this.ensure();
    const line = text.replace(/\n/g, " ").trim() + "\n";
    this._proc.stdin.write(line);

    const proc = this._proc;
    const buf = [];
    let done = false;

    proc.stdout.on("data", (chunk) => buf.push(chunk));
    proc.stdout.once("end", () => { done = true; });

    // Yield frames as they arrive
    while (!done) {
      if (abortSignal?.aborted) {
        this.interrupt();
        return;
      }
      if (buf.length > 0) {
        yield buf.shift();
      } else {
        await new Promise((r) => setTimeout(r, BYTES_PER_FRAME / (SAMPLE_RATE * 2) * 1000));
      }
    }
    while (buf.length > 0) yield buf.shift();
  }

  interrupt() {
    if (this._proc && this._proc.exitCode === null) {
      console.log(`[TTS] Interrupting Piper (pid=${this._proc.pid})`);
      this._proc.kill("SIGTERM");
      this._proc = null;
    }
  }
}

// ---------------------------------------------------------------------------
// Main Agent
// ---------------------------------------------------------------------------
async function main() {
  // Lazy-load LiveKit Agents SDK
  const { WorkerOptions, cli, defineAgent, JobContext, llm } = await import("@livekit/agents");
  const { silero } = await import("@livekit/agents-plugin-silero");

  const memory = new ConversationMemory(20);
  const piper = new PiperProcess();

  // Load persisted memory if available
  memory.load("memory.json");

  let state = State.IDLE;
  let llmAbortController = null;
  const audioBuffer = new AudioBuffer();

  // Ensure Piper is ready
  piper.ensure();

  const agent = defineAgent({
    entry: async (ctx) => {
      await ctx.connect();
      console.log("[Agent] Connected to LiveKit room");

      const vad = await silero.VAD.load();
      const vadStream = vad.stream();

      // Subscribe to participant audio
      ctx.room.on("trackSubscribed", (track, pub, participant) => {
        if (track.kind !== "audio" || participant.isLocal) return;
        const audioSource = new track.MediaStreamTrack();
        // Feed frames to VAD
        audioSource.addEventListener("audiodata", (evt) => {
          vadStream.pushFrame(evt.data);
        });
      });

      // VAD event handler
      for await (const event of vadStream) {
        if (event.type === "start_of_speech") {
          // Barge-in: interrupt if currently speaking
          if (state === State.SPEAKING) {
            console.log("[Agent] Barge-in detected — interrupting");
            piper.interrupt();
            if (llmAbortController) llmAbortController.abort();
            state = State.INTERRUPTED;
          }
          state = State.LISTENING;
          audioBuffer.clear();

        } else if (event.type === "inference_done") {
          // Each inference result contains the audio segment
          if (event.frames) {
            for (const frame of event.frames) {
              audioBuffer.push(Buffer.from(frame.data.buffer));
            }
          }

        } else if (event.type === "end_of_speech") {
          if (state !== State.LISTENING) continue;
          state = State.THINKING;

          const pcm = audioBuffer.flush();
          if (pcm.length < BYTES_PER_FRAME * 5) {
            // Too short — ignore
            state = State.IDLE;
            continue;
          }

          // STT
          let transcript;
          try {
            transcript = await transcribe(pcm);
          } catch (err) {
            console.error("[STT] Error:", err);
            state = State.IDLE;
            continue;
          }
          if (!transcript) {
            state = State.IDLE;
            continue;
          }
          console.log(`[STT] "${transcript}"`);
          memory.add("user", transcript);

          // LLM
          llmAbortController = new AbortController();
          const messages = [
            { role: "system", content: "You are a helpful, concise voice AI assistant. Keep responses short and conversational." },
            ...memory.getContext(),
          ];

          state = State.SPEAKING;
          let fullResponse = "";
          let sentenceBuffer = "";

          try {
            for await (const token of streamLLM(messages, llmAbortController.signal)) {
              if (state !== State.SPEAKING) break;
              fullResponse += token;
              sentenceBuffer += token;

              // Send sentence-by-sentence to TTS for lower latency
              const sentenceEnd = sentenceBuffer.search(/[.!?]\s/);
              if (sentenceEnd !== -1) {
                const sentence = sentenceBuffer.slice(0, sentenceEnd + 1).trim();
                sentenceBuffer = sentenceBuffer.slice(sentenceEnd + 2);
                if (sentence) {
                  for await (const _ of piper.synthesize(sentence, llmAbortController.signal)) {
                    // Audio is published via Piper's stdout → LiveKit audio source (below)
                  }
                }
              }
            }
            // Flush remaining buffer
            if (sentenceBuffer.trim() && state === State.SPEAKING) {
              for await (const _ of piper.synthesize(sentenceBuffer.trim(), llmAbortController.signal)) {}
            }
          } catch (err) {
            if (err.name !== "AbortError") console.error("[LLM] Error:", err);
          }

          if (fullResponse) {
            memory.add("assistant", fullResponse);
            memory.persist("memory.json");
          }

          state = State.IDLE;
        }
      }
    },
  });

  cli.runApp(new WorkerOptions({ agent }));
}

main().catch((err) => {
  console.error("Fatal error:", err);
  process.exit(1);
});
