"""VAD helper — thin factory around livekit.plugins.silero.

livekit-plugins-silero bundles the Silero VAD model and exposes it as a
LiveKit-compatible plugin that integrates directly with AgentSession.

Usage:
    from server.vad import load_vad
    session = AgentSession(..., vad=load_vad())
"""

import logging

from livekit.agents import vad as lk_vad
from livekit.plugins import silero

logger = logging.getLogger(__name__)


def load_vad() -> lk_vad.VAD:
    """Load and return the Silero VAD model."""
    logger.info("Loading Silero VAD")
    return silero.VAD.load()
