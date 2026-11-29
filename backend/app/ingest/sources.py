"""G9 capture from pasted text or a link (terms of service, policies online).

Links are fetched safely: only http(s), no private, loopback or link-local
addresses (checked again on every redirect), short timeout, size limit.
"""
from __future__ import annotations

import ipaddress
import socket
import urllib.error
import urllib.request
from urllib.parse import urlparse

from app.models.schemas import PageText

MAX_BYTES = 5 * 1024 * 1024
TIMEOUT_S = 12


class SourceError(ValueError):
    pass


def text_pages(text: str) -> list[PageText]:
    text = text.replace("\r\n", "\n").strip()
    if len(text) < 40:
        raise SourceError("That text is too short to explain. Paste the full agreement or terms.")
    chunks = [c for c in text.split("\f") if c.strip()] or [text]
    return [PageText(page=i + 1, text=c, source="text") for i, c in enumerate(chunks)]


def _check_host(url: str) -> None:
    p = urlparse(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        raise SourceError("Use a link that starts with http:// or https://.")
    try:
        infos = socket.getaddrinfo(p.hostname, p.port or (443 if p.scheme == "https" else 80))
    except socket.gaierror:
        raise SourceError("That website couldn't be found. Check the link.")
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast or ip.is_unspecified:
            raise SourceError("That link points to a private or local address, which SaySure won't open.")


class _SafeRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _check_host(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch_url(url: str) -> tuple[str, bytes, str]:
    """Returns (filename, data, kind) where kind is 'pdf' or 'html' or 'text'."""
    url = url.strip()
    _check_host(url)
    opener = urllib.request.build_opener(_SafeRedirects)
    req = urllib.request.Request(url, headers={"User-Agent": "SaySure/1.0 (document explainer)"})
    try:
        with opener.open(req, timeout=TIMEOUT_S) as resp:
            data = resp.read(MAX_BYTES + 1)
            ctype = (resp.headers.get("Content-Type") or "").lower()
    except SourceError:
        raise
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise SourceError(f"Couldn't open that link ({getattr(e, 'reason', e)}).")
    if len(data) > MAX_BYTES:
        raise SourceError("That page is too large.")
    name = urlparse(url).netloc + urlparse(url).path
    if data[:4] == b"%PDF" or "pdf" in ctype:
        return name, data, "pdf"
    return name, data, "html" if ("html" in ctype or b"<html" in data[:2000].lower()) else "text"


def html_to_pages(data: bytes) -> list[PageText]:
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(data, "lxml")
    for tag in soup(["script", "style", "nav", "footer", "header", "noscript", "svg", "form", "button"]):
        tag.decompose()
    main = soup.find("main") or soup.find("article") or soup.body or soup
    lines = []
    for el in main.find_all(["h1", "h2", "h3", "h4", "p", "li"]):
        t = " ".join(el.get_text(" ", strip=True).split())
        if t:
            lines.append(t if el.name not in ("h1", "h2", "h3", "h4") else t.rstrip(".:"))
    text = "\n".join(lines) or " ".join(main.get_text(" ", strip=True).split())
    return text_pages(text)
