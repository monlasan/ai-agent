"""Browser automation tools using Playwright."""

import logging

from livekit.agents import function_tool

logger = logging.getLogger(__name__)

_browser = None
_playwright = None


async def _get_browser():
    global _browser, _playwright
    if _browser is None:
        from playwright.async_api import async_playwright  # lazy import

        _playwright = await async_playwright().start()
        _browser = await _playwright.chromium.launch(headless=True)
        logger.info("Playwright browser launched")
    return _browser


@function_tool
async def browse_url(url: str) -> str:
    """Navigate to a URL and return its visible text content (up to 4000 characters).

    Args:
        url: The URL to browse.
    """
    try:
        browser = await _get_browser()
        page = await browser.new_page()
        try:
            await page.goto(url, timeout=15_000, wait_until="domcontentloaded")
            text = await page.inner_text("body")
            return text[:4000].strip()
        finally:
            await page.close()
    except Exception as exc:
        logger.warning("browse_url error for %s: %s", url, exc)
        return f"Error browsing URL: {exc}"


@function_tool
async def extract_page_data(url: str, selector: str) -> str:
    """Navigate to a URL, extract elements matching a CSS selector, and return their text.

    Args:
        url: The URL to load.
        selector: A CSS selector, e.g. "h1", ".article-body p", "#main-content".
    """
    try:
        browser = await _get_browser()
        page = await browser.new_page()
        try:
            await page.goto(url, timeout=15_000, wait_until="domcontentloaded")
            elements = await page.query_selector_all(selector)
            texts = []
            for el in elements[:20]:
                t = (await el.inner_text()).strip()
                if t:
                    texts.append(t)
            if not texts:
                return f"No elements matched selector '{selector}'."
            return "\n".join(texts)[:4000]
        finally:
            await page.close()
    except Exception as exc:
        logger.warning("extract_page_data error for %s: %s", url, exc)
        return f"Error extracting page data: {exc}"
