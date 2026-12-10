"""Unit tests for the Pygments-backed syntax highlighter."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    try:
        import PyQt6  # noqa: F401
    except Exception:
        pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import QApplication
from aura.ui.widgets.highlighter import (
    EXTENSION_ALIASES,
    TOKEN_COLORS,
    PygmentsHighlighter,
    _resolve_color,
    _short_token_name,
)


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def test_short_token_name_strips_prefix() -> None:
    from pygments.token import Comment, Keyword, Name, String

    assert _short_token_name(Keyword) == "Keyword"
    assert _short_token_name(Name.Function) == "Name.Function"
    # Pygments aliases `String` to `Literal.String`, so the canonical
    # short name is the full path. TOKEN_COLORS maps both spellings.
    assert _short_token_name(String) == "Literal.String"
    assert _short_token_name(Comment) == "Comment"
    # No stray "Token." prefix should survive.
    for tok in (Keyword, Name.Function, String, Comment):
        assert not _short_token_name(tok).startswith("Token.")


def test_resolve_color_exact_match() -> None:
    from pygments.token import Keyword

    assert _resolve_color(Keyword) == TOKEN_COLORS["Keyword"]


def test_resolve_color_walks_parent_hierarchy() -> None:
    """Name.Function.Magic should fall back to Name.Function if not exact."""
    from pygments.token import Name

    # Name.Function is in TOKEN_COLORS; a deeper subtype should resolve to it.
    color = _resolve_color(Name.Function.Magic)
    assert color == TOKEN_COLORS["Name.Function"]


def test_resolve_color_unknown_returns_none() -> None:
    from pygments.token import Generic

    # Generic.Error is not in our palette.
    assert _resolve_color(Generic.Error) is None


def test_extension_aliases_are_plain() -> None:
    assert EXTENSION_ALIASES[".py"] == "python"
    assert EXTENSION_ALIASES[".ts"] == "typescript"
    assert EXTENSION_ALIASES[".js"] == "javascript"
    assert EXTENSION_ALIASES[".rs"] == "rust"
    # Keys must include the leading dot; the highlighter looks them up that way.
    assert all(k.startswith(".") for k in EXTENSION_ALIASES)


def test_highlighter_constructs_and_formats(qapp) -> None:
    from aura.ui.qt import QTextDocument

    doc = QTextDocument()
    hl = PygmentsHighlighter(doc, ".py")
    doc.setPlainText('def f():\n    """doc"""\n    return "hi"  # note\n')
    hl.rehighlight()

    # Walk the document and confirm at least one non-default foreground
    # was applied, proving the highlighter actually colours spans.
    block = doc.firstBlock()
    colored = 0
    while block.isValid():
        it = block.begin()
        while not it.atEnd():
            frag = it.fragment()
            if frag.isValid():
                fmt = frag.charFormat()
                if fmt.foreground().style() != 0 or fmt.foreground().color().isValid():
                    colored += 1
            it += 1
        block = block.next()
    assert colored > 0, "highlighter applied no colours"


def test_highlighter_survives_unknown_language(qapp) -> None:
    from aura.ui.qt import QTextDocument

    doc = QTextDocument()
    hl = PygmentsHighlighter(doc, ".weird-extension")
    doc.setPlainText("some text\n")
    hl.rehighlight()
    assert doc.toPlainText().strip() == "some text"
