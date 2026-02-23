"""Document ingestion pipeline — feeds documents into LightRAG."""

import logging
import os
import tempfile

import httpx

logger = logging.getLogger(__name__)


async def ingest_text(text: str, source: str = "unknown") -> None:
    """Insert raw text into LightRAG."""
    try:
        from ..memory import get_lightrag

        rag = await get_lightrag()
        if rag is None:
            logger.warning("LightRAG unavailable; skipping ingestion of %s", source)
            return
        await rag.ainsert(text)
        logger.info("Ingested text from source: %s (%d chars)", source, len(text))
    except Exception as exc:
        logger.error("Ingestion failed for %s: %s", source, exc)
        raise


async def ingest_file(path: str) -> None:
    """Ingest a local file (PDF, TXT, MD) into LightRAG."""
    ext = os.path.splitext(path)[1].lower()

    if ext == ".pdf":
        text = _read_pdf(path)
    else:
        with open(path, encoding="utf-8", errors="replace") as f:
            text = f.read()

    await ingest_text(text, source=path)


async def ingest_url(url: str) -> None:
    """Fetch a URL and ingest its text content into LightRAG."""
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.get(url, follow_redirects=True)
            resp.raise_for_status()
            content_type = resp.headers.get("content-type", "")

            if "pdf" in content_type:
                # Save to temp file and ingest as PDF
                with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as tmp:
                    tmp.write(resp.content)
                    tmp_path = tmp.name
                try:
                    await ingest_file(tmp_path)
                finally:
                    os.unlink(tmp_path)
            else:
                # Plain text / HTML — strip HTML tags naively
                text = _strip_html(resp.text)
                await ingest_text(text, source=url)

    except Exception as exc:
        logger.error("URL ingestion failed for %s: %s", url, exc)
        raise


def _read_pdf(path: str) -> str:
    try:
        from pypdf import PdfReader  # type: ignore

        reader = PdfReader(path)
        pages = [page.extract_text() or "" for page in reader.pages]
        return "\n".join(pages)
    except ImportError:
        raise RuntimeError("pypdf not installed. Add pypdf>=5.1.0 to requirements.txt")


def _strip_html(html: str) -> str:
    import re

    # Remove script and style blocks
    html = re.sub(r"<(script|style)[^>]*>.*?</\1>", "", html, flags=re.DOTALL | re.IGNORECASE)
    # Remove all tags
    html = re.sub(r"<[^>]+>", " ", html)
    # Collapse whitespace
    html = re.sub(r"\s+", " ", html)
    return html.strip()
