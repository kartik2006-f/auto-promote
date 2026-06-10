"""
scraper.py — Multi-strategy web scraper with fallback chain.

Strategies:
  1. Primary: requests + BeautifulSoup (fast, lightweight)
  2. Fallback: Rotate User-Agent headers to bypass bot detection
  3. Fallback: trafilatura for advanced content extraction

Handles: timeouts, HTTP errors, bot blocking, empty pages, SSL issues.
"""

import random
import time
import logging
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup

try:
    import trafilatura
    HAS_TRAFILATURA = True
except ImportError:
    HAS_TRAFILATURA = False

from config import SCRAPE_TIMEOUT, SCRAPE_MAX_CHARS, USER_AGENTS

logger = logging.getLogger(__name__)


class ScrapeResult:
    """Container for scrape output with metadata."""

    def __init__(
        self,
        url: str,
        text: str = "",
        title: str = "",
        success: bool = False,
        strategy: str = "",
        error: str = "",
    ):
        self.url = url
        self.text = text
        self.title = title
        self.success = success
        self.strategy = strategy
        self.error = error

    def to_dict(self) -> dict:
        return {
            "url": self.url,
            "text": self.text[:200] + "..." if len(self.text) > 200 else self.text,
            "title": self.title,
            "success": self.success,
            "strategy": self.strategy,
            "error": self.error,
            "char_count": len(self.text),
        }


def _clean_text(raw: str) -> str:
    """Normalize whitespace and strip junk from extracted text."""
    lines = raw.split("\n")
    cleaned = []
    for line in lines:
        line = line.strip()
        if line and len(line) > 2:  # skip tiny fragments
            cleaned.append(line)
    text = "\n".join(cleaned)
    return text[:SCRAPE_MAX_CHARS]


def _extract_with_bs4(html: str) -> tuple[str, str]:
    """
    Extract main text content from HTML using BeautifulSoup.
    Returns (text, title).
    """
    soup = BeautifulSoup(html, "html.parser")

    # Get page title
    title = ""
    title_tag = soup.find("title")
    if title_tag:
        title = title_tag.get_text(strip=True)

    # Remove non-content elements
    for tag in soup(["script", "style", "nav", "header", "footer",
                     "aside", "iframe", "noscript", "form", "button",
                     "meta", "link"]):
        tag.decompose()

    # Try to find main content area first
    main_content = (
        soup.find("main")
        or soup.find("article")
        or soup.find("div", {"role": "main"})
        or soup.find("div", class_=lambda c: c and "content" in c.lower() if c else False)
    )

    if main_content:
        text = main_content.get_text(separator="\n", strip=True)
    else:
        text = soup.get_text(separator="\n", strip=True)

    return _clean_text(text), title


def _fetch_html(url: str, user_agent: str | None = None) -> str:
    """
    Fetch raw HTML from a URL with configurable User-Agent.
    Raises on HTTP errors or timeouts.
    """
    headers = {
        "User-Agent": user_agent or USER_AGENTS[0],
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
        "Accept-Encoding": "gzip, deflate",
        "Connection": "keep-alive",
        "Cache-Control": "no-cache",
    }

    response = requests.get(
        url,
        headers=headers,
        timeout=SCRAPE_TIMEOUT,
        allow_redirects=True,
        verify=True,
    )
    response.raise_for_status()
    return response.text


def _strategy_basic(url: str) -> ScrapeResult:
    """Strategy 1: Standard requests + BeautifulSoup."""
    logger.info("Trying strategy: basic (requests + BS4)")
    try:
        html = _fetch_html(url)
        text, title = _extract_with_bs4(html)
        if not text or len(text.strip()) < 50:
            return ScrapeResult(url, error="Page returned too little text content")
        return ScrapeResult(
            url, text=text, title=title, success=True, strategy="basic"
        )
    except requests.exceptions.Timeout:
        return ScrapeResult(url, error=f"Timeout after {SCRAPE_TIMEOUT}s")
    except requests.exceptions.HTTPError as e:
        status = e.response.status_code if e.response is not None else "unknown"
        if status == 403:
            return ScrapeResult(url, error=f"HTTP 403 Forbidden — site is blocking bots")
        elif status == 429:
            return ScrapeResult(url, error=f"HTTP 429 Rate Limited — too many requests")
        return ScrapeResult(url, error=f"HTTP {status} error")
    except requests.exceptions.SSLError:
        return ScrapeResult(url, error="SSL certificate verification failed")
    except requests.exceptions.ConnectionError:
        return ScrapeResult(url, error="Connection failed — check URL or network")
    except Exception as e:
        return ScrapeResult(url, error=f"Unexpected error: {str(e)}")


def _strategy_rotated_ua(url: str) -> ScrapeResult:
    """Strategy 2: Retry with different User-Agent headers."""
    logger.info("Trying strategy: rotated User-Agent")
    for ua in USER_AGENTS[1:]:  # Skip first (already tried)
        try:
            html = _fetch_html(url, user_agent=ua)
            text, title = _extract_with_bs4(html)
            if text and len(text.strip()) >= 50:
                return ScrapeResult(
                    url, text=text, title=title, success=True,
                    strategy="rotated_ua"
                )
        except Exception:
            continue
        time.sleep(0.5)  # Brief pause between retries

    return ScrapeResult(url, error="All User-Agent rotations failed")


def _strategy_trafilatura(url: str) -> ScrapeResult:
    """Strategy 3: Use trafilatura for advanced content extraction."""
    if not HAS_TRAFILATURA:
        return ScrapeResult(url, error="trafilatura not installed")

    logger.info("Trying strategy: trafilatura")
    try:
        downloaded = trafilatura.fetch_url(url)
        if not downloaded:
            return ScrapeResult(url, error="trafilatura could not fetch page")

        text = trafilatura.extract(
            downloaded,
            include_comments=False,
            include_tables=True,
            no_fallback=False,
        )

        if not text or len(text.strip()) < 50:
            return ScrapeResult(url, error="trafilatura extracted too little text")

        # Try to get title from the downloaded HTML
        soup = BeautifulSoup(downloaded, "html.parser")
        title_tag = soup.find("title")
        title = title_tag.get_text(strip=True) if title_tag else ""

        return ScrapeResult(
            url, text=_clean_text(text), title=title, success=True,
            strategy="trafilatura"
        )
    except Exception as e:
        return ScrapeResult(url, error=f"trafilatura error: {str(e)}")


def _strategy_ssl_fallback(url: str) -> ScrapeResult:
    """Strategy 4: Retry without SSL verification (last resort)."""
    logger.info("Trying strategy: SSL fallback (verify=False)")
    try:
        headers = {
            "User-Agent": random.choice(USER_AGENTS),
            "Accept": "text/html,application/xhtml+xml,*/*;q=0.8",
        }
        response = requests.get(
            url, headers=headers, timeout=SCRAPE_TIMEOUT,
            allow_redirects=True, verify=False,
        )
        response.raise_for_status()
        text, title = _extract_with_bs4(response.text)
        if text and len(text.strip()) >= 50:
            return ScrapeResult(
                url, text=text, title=title, success=True,
                strategy="ssl_fallback",
                error="⚠️ SSL verification was disabled for this request"
            )
        return ScrapeResult(url, error="SSL fallback returned too little text")
    except Exception as e:
        return ScrapeResult(url, error=f"SSL fallback failed: {str(e)}")


def scrape_url(url: str) -> ScrapeResult:
    """
    Scrape a URL using a cascading fallback strategy.

    Tries each strategy in order, stopping at the first success:
      1. Basic requests + BS4
      2. Rotated User-Agent headers
      3. trafilatura advanced extraction
      4. SSL verification disabled (last resort)

    Args:
        url: The URL to scrape.

    Returns:
        ScrapeResult with extracted text or error details.
    """
    # Validate URL
    try:
        parsed = urlparse(url)
        if not parsed.scheme:
            url = "https://" + url
            parsed = urlparse(url)
        if not parsed.netloc:
            return ScrapeResult(url, error="Invalid URL: no domain found")
    except Exception:
        return ScrapeResult(url, error="Could not parse URL")

    logger.info(f"Scraping: {url}")
    errors = []

    # Cascade through strategies
    strategies = [
        ("Basic fetch", _strategy_basic),
        ("User-Agent rotation", _strategy_rotated_ua),
        ("Trafilatura extraction", _strategy_trafilatura),
        ("SSL fallback", _strategy_ssl_fallback),
    ]

    for name, strategy_fn in strategies:
        result = strategy_fn(url)
        if result.success:
            logger.info(f"✅ Scrape succeeded with strategy: {result.strategy}")
            return result
        errors.append(f"{name}: {result.error}")
        logger.warning(f"Strategy '{name}' failed: {result.error}")

    # All strategies exhausted
    combined_error = " → ".join(errors)
    logger.error(f"❌ All scrape strategies failed for {url}")
    return ScrapeResult(
        url,
        error=f"All scraping strategies failed. Details: {combined_error}",
    )


if __name__ == "__main__":
    import sys
    logging.basicConfig(level=logging.INFO)
    test_url = sys.argv[1] if len(sys.argv) > 1 else "https://example.com"
    result = scrape_url(test_url)
    print(f"\n{'='*60}")
    print(f"URL:      {result.url}")
    print(f"Success:  {result.success}")
    print(f"Strategy: {result.strategy}")
    print(f"Title:    {result.title}")
    print(f"Chars:    {len(result.text)}")
    print(f"Error:    {result.error}")
    print(f"{'='*60}")
    print(f"\nText preview:\n{result.text[:500]}")
