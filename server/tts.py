"""PiperTTS — LiveKit TTS plugin backed by a persistent Piper subprocess.

Piper is invoked once at startup with --output-raw, producing a continuous
stream of raw 16-bit LE PCM on stdout. Text is written to stdin line-by-line.

Start Piper manually to test:
    echo "Hello world" | piper --model models/en_US-lessac-medium.onnx --output-raw | aplay -r 22050 -f S16_LE -t raw -
"""

import asyncio
import logging
import struct
from typing import AsyncIterable

from livekit import rtc
from livekit.agents import tts, utils

from .config import config

logger = logging.getLogger(__name__)

# Piper medium voice model output sample rate
PIPER_SAMPLE_RATE = 22050
FRAME_DURATION_MS = 20
SAMPLES_PER_FRAME = PIPER_SAMPLE_RATE * FRAME_DURATION_MS // 1000  # 441
BYTES_PER_FRAME = SAMPLES_PER_FRAME * 2  # 16-bit LE


class PiperTTSStream(tts.SynthesizeStream):
    def __init__(self, tts_instance: "PiperTTS", text: str) -> None:
        super().__init__(tts_instance)
        self._text = text

    async def _run(self) -> None:
        tts_inst: PiperTTS = self._tts  # type: ignore[assignment]
        await tts_inst._ensure_process()

        assert tts_inst._proc is not None
        line = (self._text.replace("\n", " ").strip() + "\n").encode()
        try:
            tts_inst._proc.stdin.write(line)  # type: ignore[union-attr]
            await tts_inst._proc.stdin.drain()  # type: ignore[union-attr]
        except (BrokenPipeError, ConnectionResetError):
            logger.warning("Piper pipe broken; restarting")
            await tts_inst._restart_process()
            tts_inst._proc.stdin.write(line)  # type: ignore[union-attr]
            await tts_inst._proc.stdin.drain()  # type: ignore[union-attr]

        buf = bytearray()
        try:
            while True:
                chunk = await asyncio.wait_for(
                    tts_inst._proc.stdout.read(BYTES_PER_FRAME),  # type: ignore[union-attr]
                    timeout=5.0,
                )
                if not chunk:
                    break
                buf.extend(chunk)
                while len(buf) >= BYTES_PER_FRAME:
                    frame_bytes = buf[:BYTES_PER_FRAME]
                    buf = buf[BYTES_PER_FRAME:]
                    samples = struct.unpack(f"<{SAMPLES_PER_FRAME}h", frame_bytes)
                    audio_frame = rtc.AudioFrame(
                        data=bytearray(frame_bytes),
                        sample_rate=PIPER_SAMPLE_RATE,
                        num_channels=1,
                        samples_per_channel=SAMPLES_PER_FRAME,
                    )
                    self._event_ch.send_nowait(
                        tts.SynthesizedAudio(frame=audio_frame, text=self._text)
                    )
        except asyncio.TimeoutError:
            logger.debug("Piper output stream finished (timeout = end of utterance)")


class PiperTTS(tts.TTS):
    """LiveKit TTS plugin using a persistent Piper subprocess."""

    def __init__(self) -> None:
        super().__init__(
            capabilities=tts.TTSCapabilities(streaming=False),
            sample_rate=PIPER_SAMPLE_RATE,
            num_channels=1,
        )
        self._proc: asyncio.subprocess.Process | None = None
        self._lock = asyncio.Lock()

    async def _ensure_process(self) -> None:
        async with self._lock:
            if self._proc is None or self._proc.returncode is not None:
                await self._restart_process()

    async def _restart_process(self) -> None:
        """Terminate any existing process and start a fresh Piper subprocess."""
        if self._proc and self._proc.returncode is None:
            try:
                self._proc.terminate()
                await asyncio.wait_for(self._proc.wait(), timeout=2.0)
            except Exception:
                pass
        self._proc = await asyncio.create_subprocess_exec(
            config.piper_binary,
            "--model",
            config.piper_model,
            "--output-raw",
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
        logger.info("Piper process started (pid=%d)", self._proc.pid)

    async def interrupt(self) -> None:
        """Kill the running Piper process to immediately stop audio output."""
        async with self._lock:
            if self._proc and self._proc.returncode is None:
                logger.debug("Interrupting Piper (pid=%d)", self._proc.pid)
                self._proc.terminate()
                self._proc = None

    def synthesize(self, text: str) -> PiperTTSStream:
        return PiperTTSStream(self, text)

    async def aclose(self) -> None:
        await self.interrupt()
        await super().aclose()
