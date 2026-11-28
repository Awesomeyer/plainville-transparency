"""Safe rendering helpers for public HTML."""

from __future__ import annotations

import html
from html.parser import HTMLParser
from urllib.parse import urlsplit

import markdown
from markupsafe import Markup

ALLOWED_MARKDOWN_TAGS = frozenset(
    {
        "a",
        "blockquote",
        "br",
        "code",
        "em",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "hr",
        "li",
        "ol",
        "p",
        "pre",
        "strong",
        "ul",
    }
)
ALLOWED_MARKDOWN_ATTRIBUTES = {"a": frozenset({"href", "rel", "title"})}
ALLOWED_URL_SCHEMES = frozenset({"http", "https"})
APPROVED_SOURCE_HOSTS = frozenset(
    {
        "go.boarddocs.com",
        "iframe.dacast.com",
        "plainville.northtv.net",
        "videoplayer.telvue.com",
        "www.kingphilip.org",
        "www.plainville.ma.us",
    }
)


def safe_http_url(value: object, *, allowed_hosts: frozenset[str] | None = None) -> str | None:
    """Return a validated absolute HTTP(S) URL, or ``None`` for unsafe input."""
    if not isinstance(value, str) or not value or value != value.strip():
        return None
    if "\\" in value or any(ord(char) < 32 or ord(char) == 127 for char in value):
        return None
    try:
        parsed = urlsplit(value)
        port = parsed.port
    except ValueError:
        return None
    scheme = parsed.scheme.lower()
    hostname = (parsed.hostname or "").lower().rstrip(".")
    if scheme not in ALLOWED_URL_SCHEMES or not hostname or parsed.username or parsed.password:
        return None
    expected_port = 443 if scheme == "https" else 80
    if port not in (None, expected_port):
        return None
    if allowed_hosts is not None and hostname not in allowed_hosts:
        return None
    return value


def safe_source_url(value: object) -> str | None:
    """Validate a stored official-source URL against the explicit host allowlist."""
    return safe_http_url(value, allowed_hosts=APPROVED_SOURCE_HOSTS)


class _AllowlistHTMLParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.output: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        if tag not in ALLOWED_MARKDOWN_TAGS:
            return
        cleaned: list[tuple[str, str]] = []
        allowed_attributes = ALLOWED_MARKDOWN_ATTRIBUTES.get(tag, frozenset())
        for name, value in attrs:
            name = name.lower()
            if name not in allowed_attributes or value is None:
                continue
            if name == "rel":
                continue
            if name == "href":
                value = safe_http_url(value)
                if value is None:
                    continue
            cleaned.append((name, value))
        if tag == "a":
            cleaned.append(("rel", "noopener noreferrer"))
        rendered_attributes = "".join(
            f' {name}="{html.escape(value, quote=True)}"' for name, value in cleaned
        )
        self.output.append(f"<{tag}{rendered_attributes}>")

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag in ALLOWED_MARKDOWN_TAGS and tag not in {"br", "hr"}:
            self.output.append(f"</{tag}>")

    def handle_data(self, data: str) -> None:
        self.output.append(html.escape(data))

    def handle_entityref(self, name: str) -> None:
        self.output.append(f"&amp;{html.escape(name)};")

    def handle_charref(self, name: str) -> None:
        self.output.append(f"&amp;#{html.escape(name)};")


def sanitize_generated_html(value: str) -> str:
    """Sanitize generated HTML using explicit element, attribute, and URL policies."""
    parser = _AllowlistHTMLParser()
    parser.feed(value)
    parser.close()
    return "".join(parser.output)


def render_safe_markdown(value: object) -> Markup:
    """Render Markdown, then sanitize the generated HTML before marking it safe."""
    rendered = markdown.markdown(str(value or ""))
    return Markup(sanitize_generated_html(rendered))
