from dataclasses import dataclass, field
import os


@dataclass
class Config:
    mode: str = field(default_factory=lambda: os.getenv("MODE", "online"))
    whisper_url: str = field(default_factory=lambda: os.getenv("WHISPER_URL", "http://localhost:8080"))
    llama_url: str = field(default_factory=lambda: os.getenv("LLAMA_URL", "http://localhost:8081"))
    openai_api_key: str = field(default_factory=lambda: os.getenv("OPENAI_API_KEY", ""))
    openai_model: str = field(default_factory=lambda: os.getenv("LLM_MODEL", "gpt-4o-mini"))
    mistral_api_key: str = field(default_factory=lambda: os.getenv("MISTRAL_API_KEY", ""))
    mistral_model: str = field(default_factory=lambda: os.getenv("MISTRAL_MODEL", "mistral-small-latest"))
    piper_model: str = field(default_factory=lambda: os.getenv("PIPER_MODEL", "models/en_US-lessac-medium.onnx"))
    piper_binary: str = field(default_factory=lambda: os.getenv("PIPER_BINARY", "piper"))
    max_context: int = field(default_factory=lambda: int(os.getenv("MAX_CONTEXT", "4096")))
    silence_threshold_ms: int = field(default_factory=lambda: int(os.getenv("SILENCE_THRESHOLD_MS", "400")))
    livekit_url: str = field(default_factory=lambda: os.getenv("LIVEKIT_URL", "ws://localhost:7880"))
    livekit_api_key: str = field(default_factory=lambda: os.getenv("LIVEKIT_API_KEY", ""))
    livekit_api_secret: str = field(default_factory=lambda: os.getenv("LIVEKIT_API_SECRET", ""))


config = Config()
