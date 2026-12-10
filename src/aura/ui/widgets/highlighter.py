"""Pygments-backed syntax highlighter for QPlainTextEdit.

QScintilla publishes no wheel for Python 3.13, so highlighting is implemented with
Qt's own QSyntaxHighlighter and Pygments' lexers (BSD-2-Clause).
"""
from __future__ import annotations

from pathlib import Path

from aura.ui.qt import (
    QColor,
    QFont,
    QSyntaxHighlighter,
    QTextCharFormat,
)

try:
    from pygments.lexers import TextLexer, get_lexer_for_filename
    from pygments.util import ClassNotFound

    HAVE_PYGMENTS = True
except Exception:  # pragma: no cover - pygments is a hard dep, but stay defensive
    HAVE_PYGMENTS = False


# Default (dark) syntax palette, taken from the shared design tokens.
from aura.ui.theme.tokens import DARK as _DARK

TOKEN_COLORS: dict[str, str] = dict(_DARK["syntax"])

# Suffix -> Pygments lexer alias, used as a fast path and for unknown extensions.
EXTENSION_ALIASES: dict[str, str] = {
    ".py": "python",
    ".pyi": "python",
    ".js": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".jsx": "jsx",
    ".ts": "typescript",
    ".tsx": "tsx",
    ".json": "json",
    ".jsonc": "json",
    ".html": "html",
    ".htm": "html",
    ".css": "css",
    ".scss": "scss",
    ".xml": "xml",
    ".md": "markdown",
    ".yml": "yaml",
    ".yaml": "yaml",
    ".toml": "toml",
    ".sh": "bash",
    ".bash": "bash",
    ".zsh": "bash",
    ".ps1": "powershell",
    ".bat": "batch",
    ".cmd": "batch",
    ".c": "c",
    ".h": "c",
    ".cpp": "cpp",
    ".cc": "cpp",
    ".hpp": "cpp",
    ".cs": "csharp",
    ".java": "java",
    ".kt": "kotlin",
    ".rs": "rust",
    ".go": "go",
    ".rb": "ruby",
    ".php": "php",
    ".sql": "sql",
    ".lua": "lua",
    ".swift": "swift",
    ".dart": "dart",
    ".r": "r",
    ".ini": "ini",
    ".cfg": "ini",
    ".dockerfile": "docker",
}


def _short_token_name(token) -> str:
    """Convert Pygments Token.X.Y to 'X.Y'."""
    name = str(token)
    if name.startswith("Token."):
        return name[len("Token.") :]
    return name


def _resolve_color(token, colors: dict[str, str] | None = None) -> str | None:
    """Walk up the token hierarchy until a mapped colour is found."""
    palette = colors or TOKEN_COLORS
    while token is not None:
        name = _short_token_name(token)
        if name in palette:
            return palette[name]
        token = token.parent
    return None


class PygmentsHighlighter(QSyntaxHighlighter):
    """Applies Pygments token colours block by block."""

    def __init__(
        self, document, path: str | None = None, colors: dict[str, str] | None = None
    ) -> None:
        super().__init__(document)
        self._lexer = self._make_lexer(path)
        self._font: QFont | None = None
        self._colors = dict(colors or TOKEN_COLORS)

    # -- setup ---------------------------------------------------------
    def _make_lexer(self, path: str | None):
        if not HAVE_PYGMENTS:
            return None
        if path:
            suffix = Path(path).suffix.lower()
            alias = EXTENSION_ALIASES.get(suffix)
            if alias:
                try:
                    from pygments.lexers import get_lexer_by_name

                    return get_lexer_by_name(alias, stripnl=False, ensurenl=False)
                except ClassNotFound:
                    pass
            try:
                return get_lexer_for_filename(Path(path).name, stripnl=False, ensurenl=False)
            except ClassNotFound:
                pass
        return TextLexer(stripnl=False, ensurenl=False)

    def set_path(self, path: str | None) -> None:
        self._lexer = self._make_lexer(path)
        self.rehighlight()

    def set_font(self, font: QFont) -> None:
        self._font = QFont(font)
        self.rehighlight()

    def set_colors(self, colors: dict[str, str]) -> None:
        self._colors = dict(colors)
        self.rehighlight()

    # -- highlighting --------------------------------------------------
    def highlightBlock(self, text: str) -> None:  # noqa: N802 (Qt API)
        if self._lexer is None:
            return
        try:
            tokens = self._lexer.get_tokens_unprocessed(text)
        except Exception:
            return
        for offset, token, value in tokens:
            if not value:
                continue
            color = _resolve_color(token, self._colors)
            if color is None:
                continue
            fmt = QTextCharFormat()
            fmt.setForeground(QColor(color))
            if self._font is not None:
                fmt.setFont(self._font)
            if _short_token_name(token) in {"Comment", "String.Doc"} or str(token).startswith(
                "Token.Comment"
            ):
                fmt.setFontItalic(True)
            self.setFormat(offset, len(value), fmt)
