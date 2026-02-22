"""Main voice agent entrypoint.

Run with:
    python -m server.agent start

Environment variables (see .env.example):
    MODE=online|offline
    LIVEKIT_URL, LIVEKIT_API_KEY, LIVEKIT_API_SECRET
    OPENAI_API_KEY (online mode)
    WHISPER_URL, PIPER_MODEL, PIPER_BINARY
    LLAMA_URL (offline mode)
"""

import logging

from dotenv import load_dotenv

load_dotenv()

from livekit import agents, rtc
from livekit.agents import AgentSession, Agent, JobContext, WorkerOptions, cli

from .config import config
from .llm import build_llm
from .memory import ConversationMemory
from .stt import WhisperSTT
from .state_machine import AgentState, StateMachine
from .tts import PiperTTS
from .vad import load_vad

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
logger = logging.getLogger(__name__)


class VoiceAgent(Agent):
    """Stateful voice agent with short-term conversation memory."""

    SYSTEM_PROMPT = (
        "You are a helpful, concise voice AI assistant. "
        "Keep responses short and conversational — under 3 sentences when possible."
    )

    def __init__(self) -> None:
        super().__init__(instructions=self.SYSTEM_PROMPT)
        self.memory = ConversationMemory(max_messages=int(config.max_context / 50))
        self.state_machine = StateMachine()

    async def on_user_turn_completed(
        self,
        turn_ctx,
        new_message,
    ) -> None:
        """Inject memory context before the LLM processes the user message."""
        if hasattr(new_message, "text_content"):
            self.memory.add("user", new_message.text_content)
        await super().on_user_turn_completed(turn_ctx, new_message)

    async def on_agent_turn_completed(
        self,
        turn_ctx,
        new_message,
    ) -> None:
        """Record assistant response in memory."""
        if hasattr(new_message, "text_content"):
            self.memory.add("assistant", new_message.text_content)
        await super().on_agent_turn_completed(turn_ctx, new_message)


async def entrypoint(ctx: JobContext) -> None:
    logger.info("Agent starting (mode=%s)", config.mode)
    await ctx.connect()

    tts = PiperTTS()

    session = AgentSession(
        stt=WhisperSTT(),
        llm=build_llm(),
        tts=tts,
        vad=load_vad(),
    )

    agent = VoiceAgent()
    await session.start(room=ctx.room, agent=agent)

    logger.info("Session started, generating greeting")
    await session.generate_reply(instructions="Greet the user warmly and ask how you can help.")


if __name__ == "__main__":
    cli.run_app(WorkerOptions(entrypoint_fnc=entrypoint))
