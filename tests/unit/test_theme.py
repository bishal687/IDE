from aura.core.config import AppConfig
from aura.ui.theme.tokens import (
    BREAKPOINTS,
    DARK,
    LIGHT,
    MOTION_MS,
    PANEL,
    RADIUS,
    SPACE,
    build_qss,
    resolve_theme,
    theme_contract,
    tokens_for,
)


def test_default_theme_is_dark() -> None:
    assert AppConfig().theme == "dark"


def test_resolve_theme_names() -> None:
    assert resolve_theme("dark") == "dark"
    assert resolve_theme("light") == "light"
    # Unknown values fall back to dark instead of failing.
    assert resolve_theme("nonsense") == "dark"
    assert resolve_theme("system") in ("dark", "light")


def test_stylesheets_differ_and_use_tokens() -> None:
    dark_qss = build_qss("dark")
    light_qss = build_qss("light")
    assert dark_qss != light_qss
    assert DARK["bg"] in dark_qss
    assert LIGHT["bg"] in light_qss
    assert DARK["syntax"]["Keyword"] != LIGHT["syntax"]["Keyword"]


def test_tokens_for_unknown_theme_is_dark() -> None:
    assert tokens_for("missing") is DARK


def test_design_palette_contract() -> None:
    """The KALI reference palette must stay stable."""
    assert DARK["bg"] == "#090B10"
    assert DARK["sidebar"] == "#0C0F16"
    assert DARK["panel"] == "#10141D"
    assert DARK["surface_alt"] == "#151B27"
    assert DARK["surface_hover"] == "#1B2332"
    assert DARK["accent"] == "#3478F6"
    assert DARK["accent_soft"] == "#5798FF"
    assert DARK["success"] == "#27C978"
    assert DARK["warning"] == "#F4B544"
    assert DARK["error"] == "#F06464"
    assert DARK["text"] == "#F4F6FA"
    assert DARK["text_muted"] == "#A3ADBD"
    assert DARK["text_faint"] == "#687487"
    assert DARK["border"] == "#252D3B"
    # Light theme mirrors every required key with a different value.
    for key in ("bg", "sidebar", "panel", "text", "border", "accent"):
        assert key in LIGHT
        assert LIGHT[key] != DARK[key]


def test_theme_uses_shared_scales() -> None:
    contract = theme_contract()
    assert contract["radius"]["md"] == RADIUS["md"]
    assert contract["space"]["md"] == SPACE["md"]
    assert contract["motion"]["normal"] == MOTION_MS["normal"]
    assert contract["panel"]["rail"] == PANEL["rail"]
    assert BREAKPOINTS["tablet"] == 900
    assert "breakpoints" in contract and "typography" in contract
