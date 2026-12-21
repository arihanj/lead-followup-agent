"""Fetch a company homepage and turn it into clean, readable text."""

import time
from dataclasses import dataclass

import requests
from bs4 import BeautifulSoup

TIMEOUT_S = 10  # shortcut: per connect/read, not total, and page size is uncapped; stream with a deadline for untrusted hosts at scale
MAX_CHARS = 4000
MIN_WORDS = 30
USER_AGENT = "lead-followup-agent/1.0 (reads one homepage per lead to draft a sales follow-up for human review)"
DROP_TAGS = ["script", "style", "noscript", "template", "svg", "nav", "header", "footer"]
KEEP_TAGS = ["h1", "h2", "h3", "p", "li"]


@dataclass
class FetchResult:
    text: str = ""
    title: str = ""
    ok: bool = False
    error: str | None = None
    ms: int = 0


def fetch_site(url: str | None) -> FetchResult:
    """Return the page's title and readable text (capped at 4,000 characters), or a clear error."""
    start = time.perf_counter()
    result = _fetch((url or "").strip())
    result.ms = round((time.perf_counter() - start) * 1000)
    return result


def _fetch(url: str) -> FetchResult:
    if not url:
        return FetchResult(error="No website given")
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    try:
        resp = requests.get(url, timeout=TIMEOUT_S, headers={"User-Agent": USER_AGENT})
    except requests.Timeout:
        return FetchResult(error=f"Timed out after {TIMEOUT_S} seconds")
    except requests.RequestException as e:
        return FetchResult(error=f"Could not reach the site ({type(e).__name__})")
    if resp.status_code != 200:
        return FetchResult(error=f"Site returned HTTP {resp.status_code}")
    content_type = resp.headers.get("Content-Type", "")
    if "html" not in content_type.lower():
        return FetchResult(error=f"Not an HTML page ({content_type or 'no content type'})")

    title, text = clean_html(resp.content)
    words = len(text.split())
    if words < MIN_WORDS:
        return FetchResult(text=text, title=title, error=f"Page has too little text ({words} words)")
    return FetchResult(text=text, title=title, ok=True)


def clean_html(html: bytes | str) -> tuple[str, str]:
    """Return (title, text): title, headings, paragraphs and list items in page order, minus chrome and code."""
    soup = BeautifulSoup(html, "html.parser")  # bytes in, so <meta charset> decides the encoding
    title = _squash(soup.title) if soup.title else ""
    for tag in soup(DROP_TAGS):
        tag.decompose()

    lines = [_squash(el) for el in soup.find_all(KEEP_TAGS) if not el.find(KEEP_TAGS)]  # innermost only, no repeats
    lines = [line for line in lines if line]
    body = " ".join(soup.body.get_text(" ").split()) if soup.body else ""
    if len(" ".join(lines).split()) < MIN_WORDS and len(body.split()) > len(" ".join(lines).split()):
        lines = [body]  # pages built from bare <div>s have no paragraphs: keep all visible body text

    text = "\n".join([title] + lines if title else lines)
    return title, text[:MAX_CHARS]


def _squash(el) -> str:
    return " ".join(el.get_text().split())  # "" separator keeps "<b>9</b> offices" intact
