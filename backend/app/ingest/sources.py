"""G9 capture from pasted text or a link (terms of service, policies online).

Links are fetched safely: only http(s), no private, loopback or link-local
addresses (checked again on every redirect), short timeout, size limit.
A link can be a web page, a PDF, a photo of a document or a plain-text file; Google Docs and
Google Drive share links are turned into their download links first.
"""
from __future__ import annotations

import ipaddress
import re
import socket
import zlib
import urllib.error
import urllib.request
from urllib.parse import urlparse

from app.models.schemas import PageText

MAX_BYTES = 5 * 1024 * 1024
TIMEOUT_S = 20   # some legal pages are large and slow (Google's terms: up to 6 s)
# An honest name, with the Accept headers browsers send. Checked live: a browser-like User-Agent made WhatsApp
# refuse (400), this one is accepted by WhatsApp, Google, Apple and Wikipedia.
HEADERS = {
    "User-Agent": "SaySure/1.0 (+https://github.com/dharshinik07/SaySure; document explainer)",
    "Accept": "text/html,application/xhtml+xml,application/pdf;q=0.9,text/plain;q=0.8,image/*;q=0.7,*/*;q=0.5",
    "Accept-Language": "en-IN,en;q=0.9",
    # compressed pages arrive ~5x smaller: Google's terms in 0.6 s instead of stalling for 20+ s
    "Accept-Encoding": "gzip, deflate",
}
_FILE_KINDS = {".docx": "a Word file", ".doc": "a Word file", ".xlsx": "a spreadsheet", ".xls": "a spreadsheet",
               ".pptx": "a slide deck", ".ppt": "a slide deck", ".zip": "a zip file", ".mp4": "a video", ".mp3": "an audio file"}
IMAGE_MAGIC = (b"\x89PNG", b"\xff\xd8\xff", b"RIFF", b"II*\x00", b"MM\x00*")


class SourceError(ValueError):
    pass


def text_pages(text: str) -> list[PageText]:
    text = text.replace("\r\n", "\n").strip()
    if len(text) < 40:
        raise SourceError("That text is too short to explain. Paste the full agreement or terms.")
    chunks = [c for c in text.split("\f") if c.strip()] or [text]
    return [PageText(page=i + 1, text=c, source="text") for i, c in enumerate(chunks)]


def normalize_url(url: str) -> str:
    """'example.com/terms' -> https://example.com/terms; Google Docs/Drive share links -> their download links."""
    url = (url or "").strip().strip("<>\"'")
    if url and not re.match(r"^[a-z][a-z0-9+.-]*://", url, re.I) and re.match(r"^[\w-]+(\.[\w-]+)+(:\d+)?(/|$|\?)", url):
        url = "https://" + url
    m = re.match(r"^https?://docs\.google\.com/document/d/([\w-]+)", url)
    if m:
        return f"https://docs.google.com/document/d/{m.group(1)}/export?format=txt"
    m = re.match(r"^https?://drive\.google\.com/(?:file/d/([\w-]+)|open\?id=([\w-]+))", url)
    if m:
        return f"https://drive.google.com/uc?export=download&id={m.group(1) or m.group(2)}"
    return url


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


def _http_problem(code: int) -> str:
    if code in (401, 403):
        return ("That website doesn't let apps read this page. Open it in your browser, select all the text, "
                "copy it, and use Paste text.")
    if code in (404, 410):
        return "That page wasn't found. Check the link, or open it in your browser to see if it moved."
    if code == 429:
        return "That website is busy and asked us to wait. Try again in a minute."
    if code >= 500:
        return f"That website is having problems right now (error {code}). Try again later."
    return f"That website refused the request (error {code})."


def fetch_url(url: str) -> tuple[str, bytes, str]:
    """Returns (filename, data, kind) where kind is 'pdf', 'image', 'html' or 'text'."""
    url = normalize_url(url)
    _check_host(url)
    opener = urllib.request.build_opener(_SafeRedirects)
    req = urllib.request.Request(url, headers=HEADERS)
    try:
        with opener.open(req, timeout=TIMEOUT_S) as resp:
            data = resp.read(MAX_BYTES + 1)
            ctype = (resp.headers.get("Content-Type") or "").lower()
            encoding = (resp.headers.get("Content-Encoding") or "").lower()
    except SourceError:
        raise
    except urllib.error.HTTPError as e:
        raise SourceError(_http_problem(e.code))
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        reason = getattr(e, "reason", e)
        if isinstance(reason, (TimeoutError, socket.timeout)) or "timed out" in str(reason):
            raise SourceError("That website took too long to answer. Try again, or copy the text and use Paste text.")
        raise SourceError(f"Couldn't open that link ({reason}).")
    if encoding in ("gzip", "x-gzip", "deflate"):
        data = _inflate(data, encoding)
    if len(data) > MAX_BYTES:
        raise SourceError("That page is too large (over 5 MB). Download the document and upload it instead.")
    p = urlparse(url)
    name = (p.netloc + p.path).rstrip("/") or p.netloc
    if data[:4] == b"%PDF" or "application/pdf" in ctype:
        return name, data, "pdf"
    if ctype.startswith("image/") or data[:4] in IMAGE_MAGIC or data[:3] == b"\xff\xd8\xff":
        return name, data, "image"
    head = data[:2000].lower()
    if "html" in ctype or b"<html" in head or b"<!doctype html" in head:
        return name, data, "html"
    if b"\x00" in data[:4000]:   # some other binary file: a .docx, a zip, a video...
        ext = re.search(r"\.[a-z0-9]{2,4}$", p.path.lower())
        what = _FILE_KINDS.get(ext.group(0) if ext else "", "a file SaySure can't read")
        raise SourceError(f"That link is {what}. Open it, save or print it as a PDF, and upload that. "
                          "Links to web pages, PDFs and photos work directly.")
    return name, data, "text"


def _inflate(data: bytes, encoding: str) -> bytes:
    """Decompress, but never past MAX_BYTES (a tiny compressed reply could otherwise expand without limit)."""
    wbits = 16 + zlib.MAX_WBITS if "gzip" in encoding else zlib.MAX_WBITS
    try:
        d = zlib.decompressobj(wbits)
        out = d.decompress(data, MAX_BYTES + 1)
    except zlib.error:
        try:   # some servers send raw deflate
            d = zlib.decompressobj(-zlib.MAX_WBITS)
            out = d.decompress(data, MAX_BYTES + 1)
        except zlib.error:
            raise SourceError("That page arrived damaged. Try again.")
    return out


# ---------------------------------------------------------------- web pages
_DROP_TAGS = ["script", "style", "noscript", "svg", "form", "button", "nav", "footer", "header", "aside", "iframe",
              "template", "dialog", "select", "input", "label", "canvas", "video", "audio", "picture"]
_DROP_ROLES = {"navigation", "banner", "contentinfo", "search", "complementary", "dialog", "alertdialog", "menu", "menubar"}
_CLUTTER = re.compile(r"(^|[-_\s])(cookie|consent|gdpr|skip|breadcrumb|sidebar|side-bar|menu|navbar|nav|share|social|"
                      r"subscribe|newsletter|popup|modal|banner|promo|toolbar|footer|header|masthead)([-_\s]|$)", re.I)
_BLOCKS = ["h1", "h2", "h3", "h4", "h5", "h6", "p", "li", "td", "th", "dd", "dt", "blockquote", "pre", "figcaption", "caption"]
_HEADINGS = {"h1", "h2", "h3", "h4", "h5", "h6"}


def _own_text(el) -> str:
    """The text of an element without the text of the blocks inside it (those are read on their own)."""
    from bs4 import Comment, Declaration, Doctype, NavigableString, ProcessingInstruction, Tag
    parts = []
    for child in el.children:
        if isinstance(child, (Comment, Declaration, Doctype, ProcessingInstruction)):
            continue   # e.g. Wikipedia's "<!-- Post-processing cache key ... -->"
        if isinstance(child, NavigableString):
            parts.append(str(child))
        elif isinstance(child, Tag) and child.name not in _BLOCKS and child.name != "div" and not child.find(_BLOCKS + ["div"]):
            parts.append(child.get_text(" "))
    return " ".join(" ".join(parts).split())


def html_to_pages(data: bytes) -> list[PageText]:
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(data, "lxml")
    scripts = len(soup.find_all("script"))
    for tag in soup(_DROP_TAGS):
        tag.decompose()
    for el in soup.find_all(attrs={"role": True}):
        if getattr(el, "decomposed", False) or el.attrs is None:
            continue   # already removed with its parent (live: Google's terms nest navigation inside navigation)
        if el.get("role") in _DROP_ROLES:
            el.decompose()
    # cookie banners, menus, share bars...: by id or class, but only small ones, never the page's main wrapper
    for el in list(soup.find_all(True)):
        if getattr(el, "decomposed", False) or el.attrs is None:
            continue
        marks = " ".join([el.get("id") or ""] + list(el.get("class") or []))
        if marks.strip() and _CLUTTER.search(marks) and len(el.get_text(" ", strip=True)) < 600:
            el.decompose()
    main = None
    for sel in ("main", "[role=main]", "article", "#content", "#main-content", "#main", ".content", ".main"):
        cand = soup.select_one(sel)
        if cand is not None and len(cand.get_text(" ", strip=True)) > 500:
            main = cand
            break
    main = main or soup.body or soup
    lines: list[str] = []
    for el in main.find_all(_BLOCKS + ["div"]):
        t = _own_text(el) if el.find(_BLOCKS + ["div"]) or el.name == "div" else " ".join(el.get_text(" ", strip=True).split())
        if not t or (el.name == "div" and len(t) < 40):
            continue
        if el.name in _HEADINGS:
            t = t.rstrip(".:")
        if lines and lines[-1] == t:
            continue
        lines.append(t)
    text = "\n".join(lines) or " ".join(main.get_text(" ", strip=True).split())
    if len(text) < 200 and scripts >= 3:
        raise SourceError("This page builds its text with JavaScript, so SaySure can't read it from the link. Open it in "
                          "your browser, select all the text, copy it, and use Paste text.")
    return text_pages(text)
