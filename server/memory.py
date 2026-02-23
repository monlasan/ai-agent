"""Persistent conversation memory backed by LightRAG (pgvector + AGE graph).

Falls back to in-memory deque if PostgreSQL is unavailable.
"""

import asyncio
import logging
import os
from collections import deque
from typing import Optional

logger = logging.getLogger(__name__)

# ── Globals ───────────────────────────────────────────────────────────────────
_rag_instance = None
_rag_lock = asyncio.Lock()
_pg_pool = None


async def _get_pg_pool():
    global _pg_pool
    if _pg_pool is not None:
        return _pg_pool
    try:
        import asyncpg  # type: ignore

        from .config import config

        _pg_pool = await asyncpg.create_pool(
            host=config.postgres_host,
            port=config.postgres_port,
            user=config.postgres_user,
            password=config.postgres_password,
            database=config.postgres_database,
            min_size=1,
            max_size=5,
        )
        await _init_pg_schema(_pg_pool)
        logger.info("PostgreSQL pool created (%s:%s/%s)", config.postgres_host, config.postgres_port, config.postgres_database)
        return _pg_pool
    except Exception as exc:
        logger.warning("PostgreSQL unavailable, using in-memory fallback: %s", exc)
        return None


async def _init_pg_schema(pool) -> None:
    async with pool.acquire() as conn:
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS conversation_messages (
                id          BIGSERIAL PRIMARY KEY,
                session_id  TEXT NOT NULL DEFAULT 'default',
                role        TEXT NOT NULL CHECK (role IN ('user','assistant','system')),
                content     TEXT NOT NULL,
                created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
        """)
        await conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_conv_session
            ON conversation_messages (session_id, created_at DESC)
        """)


async def get_lightrag():
    """Return (or create) the LightRAG singleton."""
    global _rag_instance
    async with _rag_lock:
        if _rag_instance is not None:
            return _rag_instance

        try:
            from lightrag import LightRAG, QueryParam  # type: ignore
            from lightrag.llm.openai import openai_complete_if_cache, openai_embed  # type: ignore
            from .config import config

            os.makedirs(config.lightrag_working_dir, exist_ok=True)

            # Choose embedding function
            if config.embedding_model.startswith("text-embedding"):
                async def embedding_func(texts):
                    return await openai_embed(texts, model=config.embedding_model)
            else:
                from sentence_transformers import SentenceTransformer  # type: ignore
                _st_model = SentenceTransformer(config.embedding_model)

                async def embedding_func(texts):
                    return _st_model.encode(texts, convert_to_numpy=True).tolist()

            pg = await _get_pg_pool()
            if pg is not None:
                # PostgreSQL-backed storages
                rag = LightRAG(
                    working_dir=config.lightrag_working_dir,
                    llm_model_func=openai_complete_if_cache,
                    embedding_func=embedding_func,
                    embedding_dim=config.embedding_dim,
                    kv_storage="PGKVStorage",
                    vector_storage="PGVectorStorage",
                    graph_storage="PGGraphStorage",
                    addon_params={
                        "host": config.postgres_host,
                        "port": config.postgres_port,
                        "user": config.postgres_user,
                        "password": config.postgres_password,
                        "database": config.postgres_database,
                    },
                )
            else:
                # Local file-based fallback
                rag = LightRAG(
                    working_dir=config.lightrag_working_dir,
                    llm_model_func=openai_complete_if_cache,
                    embedding_func=embedding_func,
                    embedding_dim=config.embedding_dim,
                )

            await rag.initialize_storages()
            _rag_instance = rag
            logger.info("LightRAG initialized (working_dir=%s)", config.lightrag_working_dir)
            return rag

        except Exception as exc:
            logger.warning("LightRAG unavailable: %s — using deque fallback", exc)
            return None


# ── History helper (used by /api/history) ─────────────────────────────────────

async def get_history(session_id: str = "default", limit: int = 50) -> list[dict]:
    pool = await _get_pg_pool()
    if pool is None:
        return []
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT role, content, created_at
            FROM conversation_messages
            WHERE session_id = $1
            ORDER BY created_at DESC
            LIMIT $2
            """,
            session_id,
            limit,
        )
    return [{"role": r["role"], "content": r["content"], "created_at": str(r["created_at"])} for r in reversed(rows)]


# ── LightRAGMemory class ──────────────────────────────────────────────────────

class LightRAGMemory:
    """Persistent memory: stores to PostgreSQL + indexes in LightRAG graph."""

    def __init__(self, session_id: str = "default", max_recent: int = 20) -> None:
        self.session_id = session_id
        self._recent: deque[dict] = deque(maxlen=max_recent)

    async def add_message(self, role: str, content: str) -> None:
        """Persist message to PostgreSQL and background-index into LightRAG."""
        self._recent.append({"role": role, "content": content})

        pool = await _get_pg_pool()
        if pool:
            try:
                async with pool.acquire() as conn:
                    await conn.execute(
                        "INSERT INTO conversation_messages (session_id, role, content) VALUES ($1, $2, $3)",
                        self.session_id, role, content,
                    )
            except Exception as exc:
                logger.warning("Failed to persist message to PG: %s", exc)

        # Background indexing into LightRAG (non-blocking)
        asyncio.create_task(self._index_into_rag(content))

    async def _index_into_rag(self, content: str) -> None:
        try:
            rag = await get_lightrag()
            if rag is not None:
                await rag.ainsert(content)
        except Exception as exc:
            logger.debug("LightRAG insert failed (non-fatal): %s", exc)

    async def get_context(self, query: str) -> str:
        """Retrieve relevant context from LightRAG for the given query."""
        try:
            from lightrag import QueryParam  # type: ignore

            rag = await get_lightrag()
            if rag is not None:
                result = await rag.aquery(query, QueryParam(mode="hybrid", top_k=5))
                if result:
                    return f"Relevant memory context:\n{result}"
        except Exception as exc:
            logger.debug("LightRAG query failed (non-fatal): %s", exc)
        return ""

    def get_recent_messages(self) -> list[dict]:
        """Return the last N messages for direct turn context."""
        return list(self._recent)

    def clear(self) -> None:
        self._recent.clear()

    def __len__(self) -> int:
        return len(self._recent)


# ── Backwards-compatible alias ────────────────────────────────────────────────

class ConversationMemory:
    """In-memory deque — retained for compatibility; prefer LightRAGMemory."""

    def __init__(self, max_messages: int = 10) -> None:
        self._messages: deque[dict] = deque(maxlen=max_messages)

    def add(self, role: str, content: str) -> None:
        self._messages.append({"role": role, "content": content})

    def get_context(self) -> list[dict]:
        return list(self._messages)

    def clear(self) -> None:
        self._messages.clear()

    def __len__(self) -> int:
        return len(self._messages)
