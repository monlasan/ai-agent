"""Main voice agent entrypoint.

Run with:
    python -m server.agent start

Environment variables (see .env.example):
    MODE=online|offline
    LIVEKIT_URL, LIVEKIT_API_KEY, LIVEKIT_API_SECRET
    OPENAI_API_KEY (online mode)
    WHISPER_URL, PIPER_MODEL, PIPER_BINARY
    LLAMA_URL (offline mode)
    POSTGRES_HOST, POSTGRES_USER, POSTGRES_PASSWORD, POSTGRES_DB (Phase 3)
"""

import logging
from datetime import datetime, timezone

from dotenv import load_dotenv

load_dotenv()

from livekit.agents import AgentSession, Agent, JobContext, WorkerOptions, cli

from .config import config
from .llm import build_llm
from .memory import ConversationMemory
from .stt import WhisperSTT
from .state_machine import AgentState, StateMachine
from .tts import PiperTTS
from .vad import load_vad
from .tools.registry import get_all_tools

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
logger = logging.getLogger(__name__)

_SYSTEM_PROMPT_TEMPLATE = """\
You are a fully capable personal AI assistant with access to tools.
You can browse the web, search for information, run calculations, remember past
conversations, and perform complex multi-step tasks. You operate in voice mode —
keep responses concise unless the user asks for detail.
Current date: {current_date}
{memory_context}"""


class PersonalAgent(Agent):
    """Stateful personal assistant with tool calling and conversation memory."""

    def __init__(self, tools: list | None = None) -> None:
        current_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        system_prompt = _SYSTEM_PROMPT_TEMPLATE.format(
            current_date=current_date,
            memory_context="",
        )
        super().__init__(instructions=system_prompt, tools=tools or [])
        self.memory = ConversationMemory(max_messages=int(config.max_context / 50))
        self.state_machine = StateMachine()

    async def on_user_turn_completed(self, turn_ctx, new_message) -> None:
        """Record user message and inject memory context before LLM call."""
        if hasattr(new_message, "text_content") and new_message.text_content:
            self.memory.add("user", new_message.text_content)
        await super().on_user_turn_completed(turn_ctx, new_message)

    async def on_agent_turn_completed(self, turn_ctx, new_message) -> None:
        """Record assistant response in memory."""
        if hasattr(new_message, "text_content") and new_message.text_content:
            self.memory.add("assistant", new_message.text_content)
        await super().on_agent_turn_completed(turn_ctx, new_message)


async def entrypoint(ctx: JobContext) -> None:
    logger.info("Agent starting (mode=%s)", config.mode)
    await ctx.connect()

    tools = await get_all_tools(include_mcp=True)
    logger.info("Loaded %d tools", len(tools))

    session = AgentSession(
        stt=WhisperSTT(),
        llm=build_llm(),
        tts=PiperTTS(),
        vad=load_vad(),
    )

    agent = PersonalAgent(tools=tools)
    await session.start(room=ctx.room, agent=agent)

    logger.info("Session started, generating greeting")
    await session.generate_reply(instructions="Greet the user warmly and ask how you can help.")


if __name__ == "__main__":
    cli.run_app(WorkerOptions(entrypoint_fnc=entrypoint))
