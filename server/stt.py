"""WhisperSTT — LiveKit STT plugin backed by a whisper.cpp HTTP server.

The whisper.cpp server must be running and accessible at config.whisper_url.
Start it with:
    whisper-server -m models/ggml-large-q5_0.bin --host 0.0.0.0 --port 8080

Audio flow:
  LiveKit sends audio frames (48 kHz, 16-bit mono by default when using AudioInputOptions).
  We accumulate the raw PCM bytes, then on flush we:
    1. Downsample to 16 kHz (whisper.cpp expects 16 kHz)
    2. Wrap in a WAV container
    3. POST to /inference
    4. Emit a FINAL_TRANSCRIPT SpeechEvent
"""

import audioop
import io
import logging
import wave
from dataclasses import dataclass
from typing import AsyncIterable

import aiohttp

from livekit.agents import stt, utils
from livekit.agents.stt import STT, SpeechEvent, SpeechEventType, SpeechStream
from livekit import rtc

from .config import config

logger = logging.getLogger(__name__)

# whisper.cpp expects 16 kHz mono PCM
WHISPER_SAMPLE_RATE = 16000
# LiveKit default sample rate for input audio
LIVEKIT_SAMPLE_RATE = 48000


def _pcm_to_wav(pcm_bytes: bytes, sample_rate: int = WHISPER_SAMPLE_RATE) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)  # 16-bit
        wf.setframerate(sample_rate)
        wf.writeframes(pcm_bytes)
    return buf.getvalue()


def _resample(pcm_bytes: bytes, from_rate: int, to_rate: int) -> bytes:
    if from_rate == to_rate:
        return pcm_bytes
    resampled, _ = audioop.ratecv(pcm_bytes, 2, 1, from_rate, to_rate, None)
    return resampled


class WhisperSTTStream(SpeechStream):
    def __init__(self, stt_instance: "WhisperSTT") -> None:
        super().__init__(stt_instance)
        self._pcm_buf = bytearray()
        self._input_sample_rate = LIVEKIT_SAMPLE_RATE

    def push_frame(self, frame: rtc.AudioFrame) -> None:
        # Capture sample rate from the first frame
        if not self._pcm_buf:
            self._input_sample_rate = frame.sample_rate
        self._pcm_buf.extend(bytes(frame.data))

    async def _run(self) -> None:
        if not self._pcm_buf:
            return

        # Resample to 16 kHz for whisper.cpp
        pcm_16k = _resample(
            bytes(self._pcm_buf),
            from_rate=self._input_sample_rate,
            to_rate=WHISPER_SAMPLE_RATE,
        )
        wav_bytes = _pcm_to_wav(pcm_16k)

        try:
            async with aiohttp.ClientSession() as session:
                form = aiohttp.FormData()
                form.add_field(
                    "file",
                    wav_bytes,
                    filename="audio.wav",
                    content_type="audio/wav",
                )
                form.add_field("response_format", "json")

                async with session.post(
                    f"{config.whisper_url}/inference", data=form, timeout=aiohttp.ClientTimeout(total=30)
                ) as resp:
                    resp.raise_for_status()
                    data = await resp.json()

            text: str = data.get("text", "").strip()
            logger.debug("Whisper transcript: %r", text)

            if text:
                self._event_ch.send_nowait(
                    SpeechEvent(
                        type=SpeechEventType.FINAL_TRANSCRIPT,
                        alternatives=[
                            stt.SpeechData(text=text, language=data.get("language", "en"))
                        ],
                    )
                )
        except Exception as exc:
            logger.error("STT inference failed: %s", exc)


class WhisperSTT(STT):
    """LiveKit STT plugin that forwards buffered audio to a whisper.cpp HTTP server."""

    def __init__(self) -> None:
        super().__init__(streaming_supported=False)

    def stream(self, *, language: str | None = None) -> WhisperSTTStream:
        return WhisperSTTStream(self)
