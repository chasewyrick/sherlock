"""Live web-page previews (OpenGraph / meta description / title + preview image).

Pure network + parsing helpers used by the desktop GUI's "Live preview" button.
The iPhone app implements the same logic in ContactLookup.fetchPreview(for:).
"""
from __future__ import annotations

import html
import re
import time
from dataclasses import dataclass
from typing import Optional
from urllib.parse import urljoin, urlparse

import requests

USER_AGENT = "SherlockApps/1.0 (+https://github.com/chasewyrick/sherlock)"
_META_RE = re.compile(r"<meta\b[^>]*>", re.I | re.S)
_ATTR_RE = re.compile(r"""([a-zA-Z_:][-a-zA-Z0-9_:.]*)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))""", re.S)
_TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.I | re.S)
_MAX_HTML = 400_000
_MAX_IMAGE = 2_500_000


@dataclass
class PagePreview:
    url: str
    final_url: str = ""
    status: Optional[int] = None
    title: str = ""
    description: str = ""
    site_name: str = ""
    image_url: str = ""
    error: str = ""
    elapsed: float = 0.0

    @property
    def host(self) -> str:
        try:
            return urlparse(self.final_url or self.url).netloc.removeprefix("www.")
        except ValueError:
            return ""


def _clean(text: str, limit: int) -> str:
    value = html.unescape(text or "")
    value = re.sub(r"\s+", " ", value).strip()
    return value if len(value) <= limit else value[: limit - 1].rstrip() + "…"


def _short_error(exc: Exception) -> str:
    if isinstance(exc, requests.exceptions.Timeout):
        return "Timeout Error"
    if isinstance(exc, requests.exceptions.SSLError):
        return "TLS/SSL error"
    if isinstance(exc, requests.exceptions.ConnectionError):
        return "Connection error"
    if isinstance(exc, requests.exceptions.MissingSchema) or isinstance(exc, requests.exceptions.InvalidURL):
        return "Invalid URL"
    return type(exc).__name__


def is_previewable(url: str) -> bool:
    try:
        parsed = urlparse(url or "")
        return parsed.scheme in ("http", "https") and bool(parsed.netloc)
    except ValueError:
        return False


def parse_html_preview(url: str, final_url: str, status: Optional[int], body: str) -> PagePreview:
    meta: dict[str, str] = {}
    for tag in _META_RE.findall(body):
        attrs: dict[str, str] = {}
        for match in _ATTR_RE.finditer(tag):
            key = match.group(1).lower()
            value = match.group(2) if match.group(2) is not None else (
                match.group(3) if match.group(3) is not None else match.group(4))
            attrs[key] = value or ""
        key = (attrs.get("property") or attrs.get("name") or attrs.get("itemprop") or "").lower()
        content = attrs.get("content", "")
        if key and content and key not in meta:
            meta[key] = content

    def pick(*keys: str) -> str:
        for key in keys:
            value = meta.get(key, "")
            if value.strip():
                return html.unescape(value)
        return ""

    title_match = _TITLE_RE.search(body)
    title = pick("og:title", "twitter:title") or (title_match.group(1) if title_match else "")
    title = _clean(title, 140) or (urlparse(final_url).netloc or final_url)
    description = _clean(pick("og:description", "twitter:description", "description"), 300)
    site_name = _clean(pick("og:site_name", "application-name"), 60)
    image = pick("og:image", "og:image:url", "twitter:image", "twitter:image:src").strip()
    if image:
        image = urljoin(final_url or url, image)
    return PagePreview(
        url=url, final_url=final_url or url, status=status, title=title, description=description,
        site_name=site_name, image_url=image,
    )


def fetch_preview(url: str, timeout: float = 10, proxy: Optional[str] = None) -> PagePreview:
    """Fetch a URL live and return its title / description / OpenGraph preview metadata."""
    if not is_previewable(url):
        return PagePreview(url=url, error="Not a web page link")
    proxies = {"http": proxy, "https": proxy} if proxy else None
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
    }
    started = time.monotonic()
    try:
        with requests.get(url, headers=headers, timeout=max(3.0, min(float(timeout), 15.0)), proxies=proxies,
                          stream=True, allow_redirects=True) as r:
            final_url = r.url
            status = r.status_code
            chunks = []
            total = 0
            for chunk in r.iter_content(16384):
                if not chunk:
                    continue
                chunks.append(chunk)
                total += len(chunk)
                if total >= _MAX_HTML:
                    break
            raw = b"".join(chunks)[:_MAX_HTML]
            encoding = r.encoding if r.encoding and r.encoding.lower() != "iso-8859-1" else None
            body = raw.decode(encoding or "utf-8", errors="replace")
        preview = parse_html_preview(url, final_url, status, body)
        preview.elapsed = time.monotonic() - started
        return preview
    except Exception as exc:
        result = PagePreview(url=url, error=_short_error(exc), elapsed=time.monotonic() - started)
        return result


def fetch_image(url: str, timeout: float = 8, proxy: Optional[str] = None) -> Optional[bytes]:
    """Download a preview image (bounded size, image content types only)."""
    if not is_previewable(url):
        return None
    proxies = {"http": proxy, "https": proxy} if proxy else None
    try:
        with requests.get(url, headers={"User-Agent": USER_AGENT, "Accept": "image/*,*/*;q=0.5"},
                          timeout=max(3.0, min(float(timeout), 12.0)), proxies=proxies, stream=True) as r:
            if r.status_code != 200:
                return None
            ctype = (r.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            if ctype and not ctype.startswith("image/"):
                return None
            chunks = []
            total = 0
            for chunk in r.iter_content(16384):
                if not chunk:
                    continue
                chunks.append(chunk)
                total += len(chunk)
                if total >= _MAX_IMAGE:
                    break
            data = b"".join(chunks)[:_MAX_IMAGE]
            return data or None
    except Exception:
        return None
