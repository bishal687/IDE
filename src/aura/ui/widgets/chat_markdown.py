"""Pure-Python Markdown segmentation and safe Qt RichText conversion for ChatPanel."""
from __future__ import annotations

import html as html_lib
import re

_FENCE_RE = re.compile(r"```([^\n`]*)\n(.*?)(?:\n```|$)", re.DOTALL)
_INLINE_CODE_RE = re.compile(r"`([^`\n]+)`")
_BOLD_RE = re.compile(r"\*\*(.+?)\*\*")
_ITALIC_RE = re.compile(r"(?<!\*)\*([^\*\n]+?)\*(?!\*)")
_HEADING_RE = re.compile(r"^(#{1,4})\s+(.+)$")
_BULLET_RE = re.compile(r"^[-*]\s+(.+)$")
_NUMBERED_RE = re.compile(r"^(\d+)\.\s+(.+)$")


def split_markdown_segments(text: str) -> list[tuple[str, str, str]]:
    """Split markdown text into [('prose'|'code', lang, content), ...].

    Supports incomplete trailing fences during live token streaming.
    """
    if not text:
        return []
    segments: list[tuple[str, str, str]] = []
    pos = 0
    for match in _FENCE_RE.finditer(text):
        start, end = match.span()
        if start > pos:
            prose = text[pos:start].strip("\n")
            if prose:
                segments.append(("prose", "", prose))
        lang = match.group(1).strip()
        code = match.group(2)
        if code.endswith("\n```"):
            code = code[:-4]
        segments.append(("code", lang or "code", code))
        pos = end
    if pos < len(text):
        tail = text[pos:].strip("\n")
        if tail:
            segments.append(("prose", "", tail))
    return segments


def _format_inline(escaped_line: str, code_bg: str, code_fg: str) -> str:
    placeholders: list[str] = []

    def _save_code(match: re.Match[str]) -> str:
        idx = len(placeholders)
        inner = match.group(1)
        placeholders.append(
            f"<code style='background:{code_bg};color:{code_fg};"
            f"padding:1px 4px;border-radius:4px;font-family:monospace'>{inner}</code>"
        )
        return f"\x00CODE{idx}\x00"

    text = _INLINE_CODE_RE.sub(_save_code, escaped_line)
    text = _BOLD_RE.sub(r"<b>\1</b>", text)
    text = _ITALIC_RE.sub(r"<i>\1</i>", text)
    for idx, snippet in enumerate(placeholders):
        text = text.replace(f"\x00CODE{idx}\x00", snippet)
    return text


def prose_to_html(md: str, tokens: dict[str, str] | None = None) -> str:
    """Convert escaped markdown prose into clean RichText HTML for QLabel."""
    if not md:
        return ""
    tok = tokens or {}
    code_bg = tok.get("bg_hover", "#22252E")
    code_fg = tok.get("accent_hover", "#A8C7FA")
    muted = tok.get("text_muted", "#8D93A5")
    heading_color = tok.get("text", "#EEF0F6")

    out_lines: list[str] = []
    for raw_line in md.splitlines():
        line = raw_line.rstrip()
        if not line.strip():
            out_lines.append("<div style='height:6px'></div>")
            continue

        h_match = _HEADING_RE.match(line.strip())
        if h_match:
            level = len(h_match.group(1))
            title = _format_inline(html_lib.escape(h_match.group(2).strip()), code_bg, code_fg)
            size = {1: "15px", 2: "14px", 3: "13px", 4: "13px"}.get(level, "13px")
            out_lines.append(
                f"<div style='font-weight:700;font-size:{size};color:{heading_color};"
                f"margin:6px 0 2px 0'>{title}</div>"
            )
            continue

        b_match = _BULLET_RE.match(line.lstrip())
        if b_match:
            indent = len(line) - len(line.lstrip())
            pad = min(32, 8 + indent * 4)
            body = _format_inline(html_lib.escape(b_match.group(1)), code_bg, code_fg)
            out_lines.append(
                f"<div style='margin:1px 0 1px {pad}px'><span style='color:{muted}'>•</span> {body}</div>"
            )
            continue

        n_match = _NUMBERED_RE.match(line.lstrip())
        if n_match:
            indent = len(line) - len(line.lstrip())
            pad = min(32, 8 + indent * 4)
            num = n_match.group(1)
            body = _format_inline(html_lib.escape(n_match.group(2)), code_bg, code_fg)
            out_lines.append(
                f"<div style='margin:1px 0 1px {pad}px'><span style='color:{muted}'>{num}.</span> {body}</div>"
            )
            continue

        body = _format_inline(html_lib.escape(line), code_bg, code_fg)
        out_lines.append(f"<div>{body}</div>")

    return "".join(out_lines)
