from dataclasses import dataclass, field
import os


@dataclass
class Config:
    # ── Agent mode ──────────────────────────────────────────────────────────
    mode: str = field(default_factory=lambda: os.getenv("MODE", "online"))

    # ── LiveKit ─────────────────────────────────────────────────────────────
    livekit_url: str = field(default_factory=lambda: os.getenv("LIVEKIT_URL", "ws://localhost:7880"))
    livekit_api_key: str = field(default_factory=lambda: os.getenv("LIVEKIT_API_KEY", ""))
    livekit_api_secret: str = field(default_factory=lambda: os.getenv("LIVEKIT_API_SECRET", ""))

    # ── LLM ─────────────────────────────────────────────────────────────────
    openai_api_key: str = field(default_factory=lambda: os.getenv("OPENAI_API_KEY", ""))
    openai_model: str = field(default_factory=lambda: os.getenv("LLM_MODEL", "gpt-4o-mini"))
    mistral_api_key: str = field(default_factory=lambda: os.getenv("MISTRAL_API_KEY", ""))
    mistral_model: str = field(default_factory=lambda: os.getenv("MISTRAL_MODEL", "mistral-small-latest"))
    llama_url: str = field(default_factory=lambda: os.getenv("LLAMA_URL", "http://localhost:8081"))

    # ── STT / TTS ───────────────────────────────────────────────────────────
    whisper_url: str = field(default_factory=lambda: os.getenv("WHISPER_URL", "http://localhost:8080"))
    piper_model: str = field(default_factory=lambda: os.getenv("PIPER_MODEL", "models/en_US-lessac-medium.onnx"))
    piper_binary: str = field(default_factory=lambda: os.getenv("PIPER_BINARY", "piper"))

    # ── Memory / context ────────────────────────────────────────────────────
    max_context: int = field(default_factory=lambda: int(os.getenv("MAX_CONTEXT", "4096")))
    silence_threshold_ms: int = field(default_factory=lambda: int(os.getenv("SILENCE_THRESHOLD_MS", "400")))

    # ── PostgreSQL ──────────────────────────────────────────────────────────
    postgres_host: str = field(default_factory=lambda: os.getenv("POSTGRES_HOST", "localhost"))
    postgres_port: int = field(default_factory=lambda: int(os.getenv("POSTGRES_PORT", "5432")))
    postgres_user: str = field(default_factory=lambda: os.getenv("POSTGRES_USER", "voiceagent"))
    postgres_password: str = field(default_factory=lambda: os.getenv("POSTGRES_PASSWORD", "changeme"))
    postgres_database: str = field(default_factory=lambda: os.getenv("POSTGRES_DB", "voiceagent"))

    # ── LightRAG ────────────────────────────────────────────────────────────
    lightrag_working_dir: str = field(default_factory=lambda: os.getenv("LIGHTRAG_WORKING_DIR", "./lightrag_data"))
    embedding_model: str = field(default_factory=lambda: os.getenv("EMBEDDING_MODEL", "sentence-transformers/all-MiniLM-L6-v2"))
    embedding_dim: int = field(default_factory=lambda: int(os.getenv("EMBEDDING_DIM", "384")))

    # ── API ─────────────────────────────────────────────────────────────────
    api_host: str = field(default_factory=lambda: os.getenv("API_HOST", "0.0.0.0"))
    api_port: int = field(default_factory=lambda: int(os.getenv("API_PORT", "8000")))

    # ── Telegram ────────────────────────────────────────────────────────────
    telegram_bot_token: str = field(default_factory=lambda: os.getenv("TELEGRAM_BOT_TOKEN", ""))
    telegram_push_url: str = field(default_factory=lambda: os.getenv("TELEGRAM_PUSH_URL", "http://telegram:8001"))

    # ── MCP ─────────────────────────────────────────────────────────────────
    mcp_server_urls: str = field(default_factory=lambda: os.getenv("MCP_SERVER_URLS", ""))  # comma-separated


config = Config()
