"""AgentLLM — LLM plugin supporting OpenAI (online), Mistral (mistral), and llama.cpp (offline).

online:  Uses livekit-plugins-openai wrapping the OpenAI Python SDK.
mistral: Uses livekit-plugins-openai pointed at Mistral's OpenAI-compatible API
         (https://api.mistral.ai/v1). No extra dependency needed.
offline: LlamaLLM calls the llama.cpp /v1/chat/completions endpoint
         (OpenAI-compatible API) and parses the SSE stream.

Set MODE=online|mistral|offline in .env.
"""

import json
import logging
from typing import AsyncIterable

import aiohttp

from livekit.agents import llm

from .config import config

logger = logging.getLogger(__name__)


def build_llm() -> llm.LLM:
    """Factory: return the appropriate LLM plugin based on MODE env var."""
    if config.mode == "offline":
        logger.info("LLM mode: offline (llama.cpp @ %s)", config.llama_url)
        return LlamaLLM()
    elif config.mode == "mistral":
        logger.info("LLM mode: mistral (%s)", config.mistral_model)
        from livekit.plugins import openai as lk_openai
        return lk_openai.LLM(
            model=config.mistral_model,
            base_url="https://api.mistral.ai/v1",
            api_key=config.mistral_api_key,
        )
    else:
        logger.info("LLM mode: online (OpenAI %s)", config.openai_model)
        from livekit.plugins import openai as lk_openai
        return lk_openai.LLM(model=config.openai_model)


class LlamaLLMStream(llm.LLMStream):
    """Streams tokens from llama.cpp /v1/chat/completions (OpenAI-compatible SSE)."""

    async def _run(self) -> None:
        messages = []
        for msg in self._chat_ctx.messages:
            role = msg.role
            if hasattr(role, "value"):
                role = role.value
            content = msg.content if isinstance(msg.content, str) else str(msg.content)
            messages.append({"role": role, "content": content})

        payload = {
            "model": "local",
            "messages": messages,
            "stream": True,
            "temperature": 0.6,
            "max_tokens": 512,
        }

        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    f"{config.llama_url}/v1/chat/completions",
                    json=payload,
                    timeout=aiohttp.ClientTimeout(total=60),
                ) as resp:
                    resp.raise_for_status()
                    async for raw_line in resp.content:
                        line = raw_line.decode().strip()
                        if not line.startswith("data: "):
                            continue
                        data = line[6:]
                        if data == "[DONE]":
                            break
                        try:
                            chunk = json.loads(data)
                        except json.JSONDecodeError:
                            continue
                        delta_content = (
                            chunk.get("choices", [{}])[0]
                            .get("delta", {})
                            .get("content", "")
                        )
                        if delta_content:
                            self._event_ch.send_nowait(
                                llm.ChatChunk(
                                    choices=[
                                        llm.Choice(
                                            delta=llm.ChoiceDelta(
                                                content=delta_content,
                                                role="assistant",
                                            )
                                        )
                                    ]
                                )
                            )
        except Exception as exc:
            logger.error("LLM inference failed: %s", exc)


class LlamaLLM(llm.LLM):
    """LiveKit LLM plugin backed by a llama.cpp HTTP server."""

    def chat(
        self,
        *,
        chat_ctx: llm.ChatContext,
        tools: list | None = None,
        **kwargs,
    ) -> LlamaLLMStream:
        return LlamaLLMStream(self, chat_ctx=chat_ctx, tools=tools or [])
