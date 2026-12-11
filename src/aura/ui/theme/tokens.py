"""KALI design tokens and theme stylesheet builder.

One source of truth for colours, spacing and chrome. Widgets that paint their
own surfaces (editor, terminal, chat, git) read tokens instead of hardcoding
hex values.

Themes: ``dark`` (default), ``light``, ``cyber`` and ``system`` (follows the OS).
"""
from __future__ import annotations

from typing import Any

THEMES = ("dark", "light", "cyber", "system")

DARK: dict[str, Any] = {
    # KALI reference palette (docs/design/KALI_DESIGN_FOUNDATION.md)
    "bg": "#090B10",
    "sidebar": "#0C0F16",
    "surface": "#10141D",
    "panel": "#10141D",
    "surface_alt": "#151B27",
    "surface_hover": "#1B2332",
    "border": "#252D3B",
    "border_strong": "#37425A",
    "text": "#F4F6FA",
    "text_muted": "#A3ADBD",
    "text_faint": "#687487",
    "accent": "#3478F6",
    "accent_soft": "#5798FF",
    "accent_border": "#3D6BC4",
    "selection": "#1C2A4D",
    "success": "#27C978",
    "warning": "#F4B544",
    "error": "#F06464",
    "editor_bg": "#0B0E14",
    "editor_fg": "#F4F6FA",
    "gutter_bg": "#0C0F16",
    "gutter_fg": "#4C586B",
    "gutter_current": "#A3ADBD",
    "current_line": "#141A26",
    "terminal_bg": "#07090E",
    "terminal_fg": "#E7EAF0",
    "card_bg": "#10141D",
    "grid_color": "#1B2332",
    "health_healthy": "#27C978",
    "health_unhealthy": "#F06464",
    "health_unknown": "#687487",
    "chat_user_bg": "#141C2E",
    "chat_user_border": "#27406E",
    "chat_assistant_bg": "#10141D",
    "chat_assistant_border": "#252D3B",
    "chat_tool_bg": "#0D121B",
    "chat_tool_border": "#1E2736",
    "chat_composer_bg": "#0E131C",
    "syntax": {
        "Keyword": "#c586c0",
        "Keyword.Type": "#4ec9b0",
        "Keyword.Constant": "#569cd6",
        "Keyword.Namespace": "#c586c0",
        "Name.Builtin": "#4ec9b0",
        "Name.Builtin.Pseudo": "#569cd6",
        "Name.Class": "#4ec9b0",
        "Name.Function": "#dcdcaa",
        "Name.Decorator": "#dcdcaa",
        "Name.Attribute": "#9cdcfe",
        "Name.Tag": "#569cd6",
        "Name.Variable": "#9cdcfe",
        "Name.Constant": "#4fc1ff",
        "String": "#ce9178",
        "Literal.String": "#ce9178",
        "String.Doc": "#6a9e57",
        "String.Escape": "#d7ba7d",
        "Number": "#b5cea8",
        "Literal.Number": "#b5cea8",
        "Comment": "#6a9955",
        "Operator": "#c6ccd2",
        "Punctuation": "#c6ccd2",
    },
}

LIGHT: dict[str, Any] = {
    "bg": "#F6F7FA",
    "sidebar": "#FFFFFF",
    "surface": "#FFFFFF",
    "panel": "#FFFFFF",
    "surface_alt": "#F0F3F8",
    "surface_hover": "#E7ECF4",
    "border": "#DDE2EA",
    "border_strong": "#C6CEDA",
    "text": "#10141B",
    "text_muted": "#5A6472",
    "text_faint": "#8C95A3",
    "accent": "#2563EB",
    "accent_soft": "#3478F6",
    "accent_border": "#A9C3F8",
    "selection": "#D6E2FD",
    "success": "#128A4E",
    "warning": "#A15C00",
    "error": "#C62828",
    "editor_bg": "#FFFFFF",
    "editor_fg": "#10141B",
    "gutter_bg": "#F3F5F9",
    "gutter_fg": "#9BA4B2",
    "gutter_current": "#3A4350",
    "current_line": "#EEF3FB",
    "terminal_bg": "#FBFCFE",
    "terminal_fg": "#10141B",
    "card_bg": "#FFFFFF",
    "grid_color": "#E7ECF4",
    "health_healthy": "#128A4E",
    "health_unhealthy": "#C62828",
    "health_unknown": "#5A6472",
    "chat_user_bg": "#EAF1FF",
    "chat_user_border": "#C9D8F5",
    "chat_assistant_bg": "#FFFFFF",
    "chat_assistant_border": "#DDE2EA",
    "chat_tool_bg": "#F6F8FB",
    "chat_tool_border": "#E3E8EF",
    "chat_composer_bg": "#FFFFFF",
    "syntax": {
        "Keyword": "#8250df",
        "Keyword.Type": "#0550ae",
        "Keyword.Constant": "#0550ae",
        "Keyword.Namespace": "#8250df",
        "Name.Builtin": "#0550ae",
        "Name.Builtin.Pseudo": "#0550ae",
        "Name.Class": "#0550ae",
        "Name.Function": "#8250df",
        "Name.Decorator": "#8250df",
        "Name.Attribute": "#953800",
        "Name.Tag": "#116329",
        "Name.Variable": "#953800",
        "Name.Constant": "#0550ae",
        "String": "#0a3069",
        "Literal.String": "#0a3069",
        "String.Doc": "#116329",
        "String.Escape": "#953800",
        "Number": "#0550ae",
        "Literal.Number": "#0550ae",
        "Comment": "#6e7781",
        "Operator": "#24292f",
        "Punctuation": "#24292f",
    },
}

CYBER: dict[str, Any] = {
    "bg": "#05070A",
    "sidebar": "#080C14",
    "surface": "#0A0E18",
    "panel": "#0C111A",
    "surface_alt": "#111926",
    "surface_hover": "#1A2336",
    "border": "#1E2838",
    "border_strong": "#2A3548",
    "text": "#E8ECF4",
    "text_muted": "#8B99AB",
    "text_faint": "#4F5E72",
    "accent": "#00F0FF",
    "accent_soft": "#40F4FF",
    "accent_border": "#00A8B4",
    "selection": "#0D2A3D",
    "success": "#00FF9D",
    "warning": "#FFB800",
    "error": "#FF3366",
    "editor_bg": "#060910",
    "editor_fg": "#E8ECF4",
    "gutter_bg": "#080C14",
    "gutter_fg": "#3A4656",
    "gutter_current": "#7A8BA3",
    "current_line": "#0E1520",
    "terminal_bg": "#030508",
    "terminal_fg": "#E8ECF4",
    "card_bg": "#0C111A",
    "grid_color": "#1A2336",
    "health_healthy": "#00FF9D",
    "health_unhealthy": "#FF3366",
    "health_unknown": "#8B99AB",
    "neon_primary": "#00F0FF",
    "neon_secondary": "#7B2FFF",
    "neon_tertiary": "#FF3366",
    "chat_user_bg": "#0D1A24",
    "chat_user_border": "#114355",
    "chat_assistant_bg": "#0C111A",
    "chat_assistant_border": "#1E2838",
    "chat_tool_bg": "#080D14",
    "chat_tool_border": "#182233",
    "chat_composer_bg": "#0A0F18",
    "syntax": {
        "Keyword": "#FF3366",
        "Keyword.Type": "#00F0FF",
        "Keyword.Constant": "#FFB800",
        "Keyword.Namespace": "#7B2FFF",
        "Name.Builtin": "#00F0FF",
        "Name.Builtin.Pseudo": "#FFB800",
        "Name.Class": "#7B2FFF",
        "Name.Function": "#00FF9D",
        "Name.Decorator": "#FFB800",
        "Name.Attribute": "#40F4FF",
        "Name.Tag": "#FF3366",
        "Name.Variable": "#40F4FF",
        "Name.Constant": "#FFB800",
        "String": "#00FF9D",
        "Literal.String": "#00FF9D",
        "String.Doc": "#8B99AB",
        "String.Escape": "#FFB800",
        "Number": "#FFB800",
        "Literal.Number": "#FFB800",
        "Comment": "#4F5E72",
        "Operator": "#E8ECF4",
        "Punctuation": "#8B99AB",
    },
}

PALETTES = {"dark": DARK, "light": LIGHT, "cyber": CYBER}

# -- token scales -------------------------------------------------------
SPACE: dict[str, int] = {"xxs": 2, "xs": 4, "sm": 6, "md": 10, "lg": 14, "xl": 20, "xxl": 28}
RADIUS: dict[str, int] = {"xs": 4, "sm": 6, "md": 8, "lg": 12, "xl": 16, "pill": 999}
MOTION_MS: dict[str, int] = {"fast": 80, "normal": 130, "slow": 200}
Z: dict[str, int] = {"base": 0, "panel": 10, "sticky": 20, "overlay": 100, "dialog": 200, "toast": 300}
PANEL = {
    "rail": 52,
    "sidebar": 272,
    "agent": 440,
    "timeline": 320,
    "preview": 360,
    "explorer": 240,
    "toolbar": 48,
    "statusbar": 26,
    "rail_button": 44,
}
LAYOUT = {"min_window_width": 1280, "min_window_height": 760}
BREAKPOINTS = {"compact": 680, "tablet": 900, "laptop": 1280, "desktop": 1600}
FONT_STACK = '"Plus Jakarta Sans", "DM Sans", "Segoe UI Variable", "Segoe UI", system-ui'
MONO_STACK = '"JetBrains Mono", "Cascadia Code", "Fira Code", "Consolas", monospace'
TYPE_SCALE: dict[str, dict[str, int | str]] = {
    "display": {"size": 17, "weight": 700},
    "title": {"size": 13, "weight": 600},
    "heading": {"size": 10, "weight": 600},
    "body": {"size": 10, "weight": 400},
    "label": {"size": 9, "weight": 500},
    "caption": {"size": 8, "weight": 400},
}
SHADOW = {
    "none": "none",
    "sm": "0 1px 3px rgba(0, 0, 0, 0.35)",
    "md": "0 4px 16px rgba(0, 0, 0, 0.45)",
    "lg": "0 8px 32px rgba(0, 0, 0, 0.55)",
    "glow": "0 0 12px rgba(52, 120, 246, 0.25)",
}


def _rgba(hex_color: str, alpha: float) -> str:
    """Convert a #RRGGBB hex string into a Qt-compatible rgba() string."""
    clean = hex_color.lstrip("#")
    if len(clean) != 6:
        return hex_color
    r = int(clean[0:2], 16)
    g = int(clean[2:4], 16)
    b = int(clean[4:6], 16)
    return f"rgba({r}, {g}, {b}, {alpha:.2f})"


def theme_contract() -> dict[str, Any]:
    """Key design values other modules and tests can rely on."""
    return {
        "themes": THEMES,
        "space": SPACE,
        "radius": RADIUS,
        "motion": MOTION_MS,
        "z": Z,
        "panel": PANEL,
        "layout": LAYOUT,
        "breakpoints": BREAKPOINTS,
        "typography": TYPE_SCALE,
        "fonts": {"ui": FONT_STACK, "mono": MONO_STACK},
    }


def resolve_theme(theme: str) -> str:
    """Map a stored theme preference to a concrete palette name."""
    if theme == "light":
        return "light"
    if theme == "cyber":
        return "cyber"
    if theme != "system":
        return "dark"
    # Follow the OS by reading the current Qt palette. Import Qt lazily so this
    # module stays importable without a display (tests, CLI helpers).
    try:
        from aura.ui.qt import QApplication

        app = QApplication.instance()
        if app is not None:
            window = app.palette().window().color()
            return "light" if window.lightness() > 128 else "dark"
    except Exception:
        pass
    return "dark"


def tokens_for(name: str) -> dict[str, Any]:
    return PALETTES.get(name, DARK)


def build_qss(theme: str = "dark") -> str:
    """Build the application stylesheet for a concrete theme name."""
    t = tokens_for(theme)
    is_cyber = theme == "cyber"
    is_light = theme == "light"

    primary_fg = "#061018" if is_cyber else "#ffffff"
    top_bevel = _rgba("#ffffff", 0.08) if not is_light else _rgba("#ffffff", 0.90)
    top_bevel_strong = _rgba("#ffffff", 0.14) if not is_light else _rgba("#ffffff", 0.95)
    accent_tint = _rgba(t["accent"], 0.14)
    accent_subtle = _rgba(t["accent"], 0.08)
    success_tint = _rgba(t["success"], 0.12)
    warning_tint = _rgba(t["warning"], 0.12)
    error_tint = _rgba(t["error"], 0.12)
    muted_tint = _rgba(t["text_muted"], 0.12)

    cyber_extra = ""
    if is_cyber:
        cyber_extra = f"""
/* -- Cyber Theme Specific -- */
QLabel#brandMark {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {t["neon_primary"]}, stop:1 {t["neon_secondary"]});
    color: #061018;
    border: 1px solid {t["accent_border"]};
}}
QToolButton#railButton:checked {{
    color: {t["neon_primary"]};
    border-left: 2px solid {t["neon_primary"]};
    background: {accent_subtle};
}}
QPushButton:hover {{
    border-color: {t["accent_border"]};
    color: {t["neon_primary"]};
}}
QPushButton[primary="true"]:hover {{
    color: #061018;
    background-color: {t["accent_soft"]};
}}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {{
    border-color: {t["neon_primary"]};
}}
"""

    return f"""
/* ======================================================
   KALI IDE — Token-Driven Desktop Design System
   ====================================================== */

/* Base reset */
QWidget {{
    color: {t["text"]};
}}

QMainWindow, QDialog, QMessageBox, QInputDialog {{
    font-family: {FONT_STACK};
    font-size: {TYPE_SCALE["body"]["size"]}pt;
    background-color: {t["bg"]};
    color: {t["text"]};
}}

/* Root surfaces */
QMainWindow, QStackedWidget {{
    background-color: {t["bg"]};
}}
QDialog {{
    background-color: {t["bg"]};
    border: 1px solid {t["border_strong"]};
}}

/* Menu bar — slim, integrated with header */
QMenuBar {{
    background-color: {t["sidebar"]};
    color: {t["text_muted"]};
    border-bottom: 1px solid {t["border"]};
    padding: 2px 6px;
    spacing: 2px;
    font-size: 9pt;
}}
QMenuBar::item {{
    padding: 4px 10px;
    background: transparent;
    border-radius: {RADIUS["sm"]}px;
}}
QMenuBar::item:selected {{
    background: {t["surface_alt"]};
    color: {t["text"]};
}}

/* Context menus — elevated floating card style */
QMenu {{
    background-color: {t["surface"]};
    color: {t["text"]};
    border: 1px solid {t["border_strong"]};
    border-radius: {RADIUS["md"]}px;
    padding: 6px;
    font-size: 9pt;
}}
QMenu::item {{
    padding: 7px 22px 7px 12px;
    border-radius: {RADIUS["sm"]}px;
    margin: 1px 0;
}}
QMenu::item:selected {{
    background-color: {t["selection"]};
    color: {t["text"]};
}}
QMenu::separator {{
    height: 1px;
    background: {t["border"]};
    margin: 5px 8px;
}}
QMenu::item:disabled {{
    color: {t["text_faint"]};
}}

/* Toolbars */
QToolBar {{
    background: {t["surface"]};
    border: none;
    spacing: 4px;
    padding: 3px;
}}
QToolButton {{
    background: transparent;
    color: {t["text_muted"]};
    border: 1px solid transparent;
    border-radius: {RADIUS["md"]}px;
    padding: 5px 8px;
    font-size: 9pt;
}}
QToolButton:hover {{
    background: {t["surface_alt"]};
    color: {t["text"]};
}}
QToolButton:pressed {{
    background: {t["surface_hover"]};
}}
QToolButton:disabled {{
    color: {t["text_faint"]};
}}

/* Status bar — refined bottom strip */
QStatusBar {{
    background: {t["sidebar"]};
    color: {t["text_faint"]};
    border-top: 1px solid {t["border"]};
    min-height: {PANEL["statusbar"]}px;
    padding: 0 10px;
    font-size: 8pt;
}}
QStatusBar::item {{ border: none; }}
QStatusBar QLabel#usageIndicator,
QStatusBar QLabel#costIndicator,
QStatusBar QLabel#modelIndicator,
QStatusBar QLabel#projectIndicator {{
    color: {t["text_muted"]};
    padding: 0 10px;
    font-family: {MONO_STACK};
    font-size: 8pt;
}}
QStatusBar QLabel#costIndicator,
QStatusBar QLabel#modelIndicator,
QStatusBar QLabel#usageIndicator {{
    border-left: 1px solid {t["border"]};
}}
QStatusBar QLabel#budgetIndicator {{
    color: {t["warning"]};
    background: {warning_tint};
    border-radius: {RADIUS["xs"]}px;
    padding: 1px 8px;
    margin: 2px 4px;
    font-size: 8pt;
    font-weight: 600;
}}
QStatusBar QLabel#budgetIndicator[state="over"] {{
    color: {t["error"]};
    background: {error_tint};
    font-weight: 600;
}}

/* Dock widgets — crisp, borderless containers with clean title strip */
QDockWidget {{
    background: {t["panel"]};
    color: {t["text_muted"]};
    font-weight: 500;
    border: none;
    titlebar-close-icon: url(none);
    titlebar-normal-icon: url(none);
}}
QDockWidget > QWidget {{
    background: {t["panel"]};
}}
QDockWidget::title {{
    background: {t["sidebar"]};
    color: {t["text_faint"]};
    padding: 8px 14px;
    border-bottom: 1px solid {t["border"]};
    font-size: 8pt;
    font-weight: 600;
    letter-spacing: 0.7px;
    text-transform: uppercase;
}}
QDockWidget::close-button, QDockWidget::float-button {{
    background: transparent;
    border: none;
    padding: 0;
    width: 0;
}}

/* Tree / list / table views */
QTreeView, QTreeWidget, QListView, QListWidget, QTableView, QTableWidget {{
    background-color: {t["bg"]};
    color: {t["text"]};
    border: 1px solid {t["border"]};
    border-radius: {RADIUS["md"]}px;
    selection-background-color: {t["selection"]};
    selection-color: {t["text"]};
    alternate-background-color: transparent;
    show-decoration-selected: 1;
    outline: none;
    padding: 4px;
}}
QTreeView#explorerTree, QTreeWidget#flatTree, QTableWidget#flatTable {{
    border: none;
    border-radius: 0px;
    padding: 4px 2px;
}}
QScrollArea, QAbstractScrollArea {{
    background: {t["panel"]};
    border: none;
}}
QScrollArea::viewport, QAbstractScrollArea::viewport {{
    background: transparent;
}}
QTreeView::item, QTreeWidget::item, QListView::item, QListWidget::item {{
    padding: 6px 10px;
    border-radius: {RADIUS["sm"]}px;
    margin: 1px 2px;
}}
QTableView::item, QTableWidget::item {{
    padding: 6px 10px;
    border-bottom: 1px solid {_rgba(t["border"], 0.45)};
}}
QTreeView::item:hover, QTreeWidget::item:hover, QListView::item:hover, QListWidget::item:hover, QTableView::item:hover {{
    background: {t["surface_alt"]};
}}
QTreeView::item:selected, QTreeWidget::item:selected, QListView::item:selected, QListWidget::item:selected, QTableView::item:selected, QTableWidget::item:selected {{
    background: {t["selection"]};
    color: {t["text"]};
}}
QTreeView::branch {{
    background: transparent;
}}

/* Text editors */
QPlainTextEdit, QTextEdit {{
    background-color: {t["editor_bg"]};
    color: {t["text"]};
    border: 1px solid {t["border"]};
    border-radius: {RADIUS["md"]}px;
    selection-background-color: {t["selection"]};
    selection-color: {t["text"]};
    padding: 8px;
    font-size: 10pt;
}}

/* Input fields — elevated focus ring */
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QFontComboBox {{
    background-color: {t["surface"]};
    color: {t["text"]};
    border: 1px solid {t["border"]};
    border-radius: {RADIUS["md"]}px;
    padding: 6px 11px;
    min-height: 22px;
    selection-background-color: {t["selection"]};
    selection-color: {t["text"]};
    font-size: 9pt;
}}
QLineEdit:hover, QComboBox:hover, QSpinBox:hover, QDoubleSpinBox:hover, QFontComboBox:hover,
QPlainTextEdit:hover, QTextEdit:hover {{
    border-color: {t["border_strong"]};
}}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QComboBox:focus,
QSpinBox:focus, QDoubleSpinBox:focus, QFontComboBox:focus {{
    border: 1px solid {t["accent"]};
    background-color: {t["surface"]};
}}
QLineEdit[readOnly="true"] {{
    background-color: {t["surface_alt"]};
    color: {t["text_muted"]};
    border-color: {t["border"]};
}}
QComboBox::drop-down {{
    border: none;
    width: 22px;
    padding-right: 6px;
}}
QComboBox QAbstractItemView {{
    background-color: {t["surface"]};
    color: {t["text"]};
    border: 1px solid {t["border_strong"]};
    border-radius: {RADIUS["sm"]}px;
    selection-background-color: {t["selection"]};
    padding: 4px;
    outline: none;
}}

/* Tab bar — crisp underline tabs with subtle hover pill */
QTabWidget::pane {{
    border: none;
    border-top: 1px solid {t["border"]};
    background: {t["bg"]};
}}
QTabBar {{
    background: {t["sidebar"]};
}}
QTabBar::tab {{
    background: transparent;
    color: {t["text_faint"]};
    padding: 8px 16px;
    border: none;
    border-bottom: 2px solid transparent;
    margin-right: 2px;
    font-size: 9pt;
    font-weight: 500;
}}
QTabBar::tab:selected {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {t["surface_alt"]}, stop:1 {t["bg"]});
    color: {t["text"]};
    border-bottom: 2px solid {t["accent"]};
    font-weight: 600;
}}
QTabBar::tab:hover:!selected {{
    background: {t["surface_alt"]};
    color: {t["text_muted"]};
}}
QTabBar::close-button {{
    image: none;
    background: transparent;
}}

/* Buttons — default, primary, secondary, danger */
QPushButton {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {t["surface_hover"]}, stop:1 {t["surface_alt"]});
    color: {t["text"]};
    border: 1px solid {t["border"]};
    border-top-color: {t["border_strong"]};
    padding: 6px 14px;
    border-radius: {RADIUS["md"]}px;
    font-weight: 500;
    font-size: 9pt;
    min-height: 20px;
}}
QPushButton:hover {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {t["surface_hover"]}, stop:1 {t["surface_hover"]});
    border-color: {t["border_strong"]};
}}
QPushButton:pressed {{
    background: {t["surface"]};
    border-top-color: {t["border"]};
}}
QPushButton:focus, QToolButton:focus {{
    border-color: {t["accent"]};
}}
QPushButton:disabled {{
    color: {t["text_faint"]};
    background-color: {t["surface"]};
    border-color: {t["border"]};
}}
QPushButton[secondary="true"] {{
    background-color: transparent;
    color: {t["text_muted"]};
    border: 1px solid {t["border"]};
    font-weight: 500;
}}
QPushButton[secondary="true"]:hover {{
    background-color: {t["surface_alt"]};
    color: {t["text"]};
    border-color: {t["border_strong"]};
}}
QPushButton[primary="true"] {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {t["accent_soft"]}, stop:1 {t["accent"]});
    color: {primary_fg};
    border: 1px solid {t["accent_border"]};
    border-top-color: {_rgba("#ffffff", 0.28)};
    font-weight: 600;
}}
QPushButton[primary="true"]:hover {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {t["accent_soft"]}, stop:1 {t["accent_soft"]});
}}
QPushButton[primary="true"]:disabled {{
    background-color: {t["surface_alt"]};
    color: {t["text_faint"]};
    border-color: {t["border"]};
}}
QPushButton[danger="true"] {{
    color: {t["error"]};
    border: 1px solid {_rgba(t["error"], 0.45)};
    background: {_rgba(t["error"], 0.06)};
    font-weight: 500;
}}
QPushButton[danger="true"]:hover {{
    background: {error_tint};
    border-color: {t["error"]};
}}

/* Splitter handles — hairline dividers */
QSplitter::handle {{
    background-color: {t["border"]};
}}
QSplitter::handle:horizontal {{ width: 1px; }}
QSplitter::handle:vertical {{ height: 1px; }}
QSplitter::handle:hover {{
    background-color: {t["accent"]};
}}

/* Scrollbars — minimal, subtle */
QScrollBar:vertical {{
    background: transparent;
    width: 8px;
    margin: 0;
}}
QScrollBar::handle:vertical {{
    background: {t["border_strong"]};
    border-radius: 4px;
    min-height: 28px;
    margin: 2px;
}}
QScrollBar::handle:vertical:hover {{
    background: {t["text_faint"]};
}}
QScrollBar:horizontal {{
    background: transparent;
    height: 8px;
    margin: 0;
}}
QScrollBar::handle:horizontal {{
    background: {t["border_strong"]};
    border-radius: 4px;
    min-width: 28px;
    margin: 2px;
}}
QScrollBar::handle:horizontal:hover {{
    background: {t["text_faint"]};
}}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0px; width: 0px; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

/* Table header */
QHeaderView::section {{
    background-color: {t["surface_alt"]};
    color: {t["text_faint"]};
    padding: 6px 10px;
    border: none;
    border-bottom: 1px solid {t["border"]};
    font-weight: 600;
    font-size: 8pt;
    letter-spacing: 0.5px;
    text-transform: uppercase;
}}

/* Group box — modern beveled card */
QGroupBox {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {t["surface_alt"]}, stop:0.18 {t["surface"]}, stop:1 {t["panel"]});
    border: 1px solid {t["border"]};
    border-top-color: {t["border_strong"]};
    border-radius: {RADIUS["lg"]}px;
    margin-top: 14px;
    padding: 18px 14px 14px 14px;
    font-weight: 600;
    font-size: 9pt;
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    left: 12px;
    padding: 0 8px;
    color: {t["text_muted"]};
    background: {t["bg"]};
    font-size: 8pt;
    font-weight: 600;
    letter-spacing: 0.5px;
    text-transform: uppercase;
}}

/* Tooltips */
QToolTip {{
    background-color: {t["surface_hover"]};
    color: {t["text"]};
    border: 1px solid {t["border_strong"]};
    padding: 5px 9px;
    border-radius: {RADIUS["sm"]}px;
    font-size: 8pt;
}}

/* Checkboxes */
QCheckBox {{
    spacing: 8px;
    color: {t["text"]};
    font-size: 9pt;
}}
QCheckBox::indicator {{
    width: 16px;
    height: 16px;
    border-radius: {RADIUS["xs"]}px;
    border: 1px solid {t["border_strong"]};
    background: {t["surface"]};
}}
QCheckBox::indicator:hover {{
    border-color: {t["accent"]};
}}
QCheckBox::indicator:checked {{
    background: {t["accent"]};
    border-color: {t["accent"]};
}}

/* Radio buttons */
QRadioButton {{
    spacing: 8px;
    color: {t["text"]};
    font-size: 9pt;
}}
QRadioButton::indicator {{
    width: 16px;
    height: 16px;
    border-radius: 8px;
    border: 1px solid {t["border_strong"]};
    background: {t["surface"]};
}}
QRadioButton::indicator:checked {{
    background: {t["accent"]};
    border: 4px solid {t["surface"]};
    outline: 1px solid {t["accent"]};
}}

/* Progress bar */
QProgressBar {{
    background: {t["surface_alt"]};
    color: transparent;
    border: none;
    border-radius: 3px;
    min-height: 6px;
    max-height: 6px;
    text-align: center;
}}
QProgressBar::chunk {{
    background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 {t["accent"]}, stop:1 {t["accent_soft"]});
    border-radius: 3px;
}}

/* ======================================================
   KALI shell chrome
   ====================================================== */

/* Header toolbar */
QToolBar#appHeaderBar {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {t["surface"]}, stop:1 {t["sidebar"]});
    border: none;
    border-bottom: 1px solid {t["border_strong"]};
    padding: 0 6px;
    spacing: 0;
    min-height: {PANEL["toolbar"]}px;
}}
QFrame#appHeader {{
    background: transparent;
    border: none;
}}

/* Context sidebar */
QWidget#contextSidebar {{
    background: {t["panel"]};
    border-right: 1px solid {t["border"]};
}}
QWidget#contextBody {{
    background: {t["panel"]};
}}
QFrame#contextCard, QFrame#panelCard, QFrame#settingsCard {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {t["surface"]}, stop:1 {t["panel"]});
    border: 1px solid {t["border"]};
    border-top-color: {t["border_strong"]};
    border-radius: {RADIUS["lg"]}px;
}}
QPushButton#contextFile {{
    text-align: left;
    padding: 6px 10px;
    font-family: {MONO_STACK};
    font-size: 8pt;
    border-radius: {RADIUS["sm"]}px;
}}

/* Panel toolbars & filter bars */
QWidget#panelToolbar, QWidget#terminalSessionBar, QWidget#explorerFilterBar, QWidget#find_bar {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {t["surface"]}, stop:1 {t["sidebar"]});
    border-bottom: 1px solid {t["border"]};
}}
QWidget#terminalInputRow {{
    background: {t["sidebar"]};
    border-top: 1px solid {t["border"]};
}}

/* Chat panel */
QWidget#chatPanel {{
    background: {t["bg"]};
}}
QFrame#chatHeaderBar {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {t["surface"]}, stop:1 {t["sidebar"]});
    border-bottom: 1px solid {t["border"]};
    border-radius: 0px;
}}

/* Banner chips */
QFrame#kiloBanner {{
    background: {t["surface"]};
    border: 1px solid {t["border"]};
    border-radius: {RADIUS["md"]}px;
}}
QFrame#kiloBanner[state="warn"] {{ border-color: {t["warning"]}; }}
QFrame#kiloBanner[state="error"] {{ border-color: {t["error"]}; }}
QFrame#kiloBanner[state="ok"] {{ border-color: {t["success"]}; }}

/* Tool, Thought & Plan cards */
QFrame#toolCard {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {t["surface_alt"]}, stop:1 {t["chat_tool_bg"]});
    border: 1px solid {t["chat_tool_border"]};
    border-top-color: {top_bevel};
    border-radius: {RADIUS["md"]}px;
}}
QFrame#toolCard[state="run"] {{
    border-color: {_rgba(t["accent"], 0.45)};
    background: {accent_subtle};
}}
QFrame#toolCard[state="done"] {{
    border-color: {_rgba(t["success"], 0.40)};
}}
QFrame#toolCard[state="fail"] {{
    border-color: {_rgba(t["error"], 0.50)};
    background: {error_tint};
}}
QFrame#thoughtCard {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {t["surface_alt"]}, stop:1 {t["panel"]});
    border: 1px solid {_rgba(t["accent"], 0.32)};
    border-top-color: {top_bevel};
    border-radius: {RADIUS["md"]}px;
}}
QLabel#toolCardBadge {{
    color: {t["accent_soft"]};
    font-size: 9pt;
    font-weight: 700;
}}
QLabel#toolCardTitle {{
    color: {t["text"]};
    font-size: 9pt;
    font-weight: 600;
}}
QLabel#toolCardPreview {{
    color: {t["text_faint"]};
    font-family: {MONO_STACK};
    font-size: 8pt;
}}
QPlainTextEdit#toolCardBody {{
    background: {t["editor_bg"]};
    color: {t["text_muted"]};
    border: 1px solid {t["border"]};
    border-radius: {RADIUS["sm"]}px;
    font-family: {MONO_STACK};
    font-size: 8pt;
    padding: 6px;
}}

/* Plan card */
QFrame#planCard {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {t["surface_alt"]}, stop:1 {t["surface"]});
    border: 1px solid {t["accent_border"]};
    border-top-color: {top_bevel_strong};
    border-radius: {RADIUS["md"]}px;
}}
QLabel#planStepRow {{
    color: {t["text_muted"]};
    font-size: 9pt;
    padding: 1px 0;
}}

/* Chat starters, context chips & inline code actions */
QPushButton#starterBtn {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {t["surface_alt"]}, stop:1 {t["surface"]});
    color: {t["text"]};
    border: 1px solid {t["border"]};
    border-top-color: {t["border_strong"]};
    border-radius: {RADIUS["md"]}px;
    padding: 7px 12px;
    text-align: left;
    font-size: 9pt;
    font-weight: 500;
}}
QPushButton#starterBtn:hover {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {t["surface_hover"]}, stop:1 {t["surface_alt"]});
    border-color: {t["accent_border"]};
}}
QPushButton#contextChip {{
    background: {accent_subtle};
    color: {t["accent_soft"]};
    border: 1px solid {t["accent_border"]};
    border-radius: {RADIUS["sm"]}px;
    padding: 2px 8px;
    font-size: 8pt;
    font-weight: 500;
}}
QPushButton#contextChip:hover {{
    background: {error_tint};
    color: {t["error"]};
    border-color: {_rgba(t["error"], 0.45)};
}}
QPushButton#codeBlockBtn {{
    background: transparent;
    color: {t["text_muted"]};
    border: 1px solid {t["border"]};
    border-radius: {RADIUS["xs"]}px;
    padding: 2px 7px;
    font-size: 8pt;
    min-height: 16px;
}}
QPushButton#codeBlockBtn:hover {{
    background: {t["surface_hover"]};
    color: {t["text"]};
    border-color: {t["border_strong"]};
}}

/* Compact action buttons */
QToolButton#compactAction {{
    background: {t["surface_alt"]};
    color: {t["text_muted"]};
    border: 1px solid {t["border"]};
    border-radius: {RADIUS["sm"]}px;
    padding: 3px 8px;
    font-size: 8pt;
    font-weight: 500;
}}
QToolButton#compactAction:hover {{
    background: {t["surface_hover"]};
    color: {t["text"]};
    border-color: {t["border_strong"]};
}}
QPushButton#compactButton {{
    background: {t["surface_alt"]};
    color: {t["text"]};
    border: 1px solid {t["border"]};
    border-radius: {RADIUS["sm"]}px;
    padding: 4px 10px;
    font-size: 8pt;
    font-weight: 500;
    min-height: 18px;
}}
QPushButton#compactButton:hover {{
    background: {t["surface_hover"]};
    border-color: {t["border_strong"]};
}}
QPushButton#compactButton[primary="true"] {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {t["accent_soft"]}, stop:1 {t["accent"]});
    color: {primary_fg};
    border: 1px solid {t["accent_border"]};
    border-top-color: {_rgba("#ffffff", 0.28)};
    font-weight: 600;
}}
QPushButton#compactButton[primary="true"]:hover {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {t["accent_soft"]}, stop:1 {t["accent_soft"]});
}}
QPushButton#compactButton[secondary="true"] {{
    background: transparent;
    color: {t["text_muted"]};
    border-color: {t["border"]};
}}
QPushButton#compactButton[secondary="true"]:hover {{
    background: {t["surface_alt"]};
    color: {t["text"]};
    border-color: {t["border_strong"]};
}}
QPushButton#compactButton[danger="true"] {{
    color: {t["error"]};
    border-color: {_rgba(t["error"], 0.45)};
    background: {_rgba(t["error"], 0.06)};
}}
QPushButton#compactButton[danger="true"]:hover {{
    background: {error_tint};
    border-color: {t["error"]};
}}

/* Brand identity */
QLabel#brandMark {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 {t["accent"]}, stop:1 {t["accent_soft"]});
    color: {primary_fg};
    border-radius: {RADIUS["sm"]}px;
    font-weight: 700;
    font-size: 11pt;
    min-width: 26px;
    min-height: 26px;
    max-width: 26px;
    max-height: 26px;
    qproperty-alignment: AlignCenter;
}}
QLabel#brandWord {{
    font-size: 11pt;
    font-weight: 700;
    letter-spacing: 0.8px;
    color: {t["text"]};
}}

/* Header pills */
QToolButton#headerPill {{
    background: {t["surface_alt"]};
    color: {t["text_muted"]};
    border: 1px solid {t["border"]};
    border-radius: {RADIUS["sm"]}px;
    padding: 4px 10px;
    font-size: 8pt;
    font-weight: 500;
}}
QToolButton#headerPill:hover {{
    border-color: {t["border_strong"]};
    background: {t["surface_hover"]};
    color: {t["text"]};
}}
QComboBox#headerPill {{
    background: {t["surface_alt"]};
    color: {t["text_muted"]};
    border: 1px solid {t["border"]};
    border-radius: {RADIUS["sm"]}px;
    padding: 3px 8px;
    min-height: 18px;
    font-size: 8pt;
    font-weight: 500;
}}
QComboBox#headerPill:hover {{
    border-color: {t["border_strong"]};
    background: {t["surface_hover"]};
    color: {t["text"]};
}}
QComboBox#headerPill:focus {{
    border-color: {t["accent"]};
    color: {t["text"]};
}}

/* Terminal & Output surfaces */
QPlainTextEdit#terminalOutput {{
    background: {t["terminal_bg"]};
    color: {t["terminal_fg"]};
    border: none;
    border-radius: 0px;
    padding: 10px 14px;
    font-family: {MONO_STACK};
    font-size: 10pt;
    selection-background-color: {t["selection"]};
}}
QLabel#terminalPrompt {{
    color: {t["accent"]};
    font-family: {MONO_STACK};
    font-weight: 700;
    font-size: 10pt;
    padding: 0 4px;
}}
QLineEdit#terminalInput {{
    background: transparent;
    border: none;
    color: {t["terminal_fg"]};
    font-family: {MONO_STACK};
    font-size: 10pt;
    padding: 4px 6px;
}}
QPlainTextEdit#outputLog {{
    background: {t["terminal_bg"]};
    color: {t["text_muted"]};
    border: none;
    border-radius: 0px;
    padding: 10px 14px;
    font-family: {MONO_STACK};
    font-size: 9pt;
    selection-background-color: {t["selection"]};
}}

/* Search bar — centred omnibox */
QLineEdit#searchBar {{
    background: {t["surface_alt"]};
    color: {t["text_muted"]};
    border: 1px solid {t["border"]};
    border-radius: {RADIUS["md"]}px;
    padding: 5px 12px;
    min-height: 22px;
    font-size: 9pt;
}}
QLineEdit#searchBar:hover {{
    border-color: {t["border_strong"]};
    color: {t["text"]};
    background: {t["surface_hover"]};
}}
QLineEdit#searchBar:focus {{
    border-color: {t["accent"]};
    background: {t["surface"]};
    color: {t["text"]};
}}

/* Status chips & badges */
QLabel#chip {{
    background: {t["surface_alt"]};
    color: {t["text_muted"]};
    border: 1px solid {t["border"]};
    border-radius: {RADIUS["sm"]}px;
    padding: 3px 9px;
    font-size: 8pt;
    font-weight: 500;
}}
QLabel#chip[state="busy"] {{
    color: {t["accent_soft"]};
    border-color: {t["accent_border"]};
    background: {accent_tint};
}}
QLabel#chip[state="done"] {{
    color: {t["success"]};
    border-color: {_rgba(t["success"], 0.45)};
    background: {success_tint};
}}
QLabel#chip[state="fail"] {{
    color: {t["error"]};
    border-color: {_rgba(t["error"], 0.45)};
    background: {error_tint};
}}
QLabel#chip[state="warn"] {{
    color: {t["warning"]};
    border-color: {_rgba(t["warning"], 0.45)};
    background: {warning_tint};
}}
QLabel#healthChip {{
    font-size: 10pt;
    padding: 0 3px;
}}
QLabel#healthChip[state="healthy"] {{ color: {t["health_healthy"]}; }}
QLabel#healthChip[state="unhealthy"] {{ color: {t["health_unhealthy"]}; }}
QLabel#healthChip[state="checking"] {{ color: {t["warning"]}; }}

/* Header icon buttons */
QToolButton#headerIcon {{
    background: transparent;
    border: 1px solid transparent;
    color: {t["text_faint"]};
    font-size: 11pt;
    padding: 4px 7px;
    border-radius: {RADIUS["sm"]}px;
}}
QToolButton#headerIcon:hover {{
    color: {t["text"]};
    background: {t["surface_alt"]};
    border-color: {t["border"]};
}}

/* ======================================================
   Navigation rail — left icon strip
   ====================================================== */
QToolBar#navRail {{
    background: {t["sidebar"]};
    border: none;
    border-right: 1px solid {t["border"]};
    padding: 0px;
    spacing: 2px;
    min-width: {PANEL["rail"]}px;
    max-width: {PANEL["rail"]}px;
}}
QToolButton#railButton {{
    background: transparent;
    color: {t["text_faint"]};
    border: none;
    border-radius: {RADIUS["sm"]}px;
    padding: 6px 2px;
    font-size: 7pt;
    font-weight: 500;
    min-width: 44px;
    max-width: 44px;
    min-height: 44px;
    max-height: 44px;
}}
QToolButton#railButton:hover {{
    background: {t["surface_alt"]};
    color: {t["text_muted"]};
}}
QToolButton#railButton:pressed {{
    background: {t["surface_hover"]};
}}
QToolButton#railButton:checked {{
    background: {accent_subtle};
    color: {t["text"]};
    border-left: 2px solid {t["accent"]};
    border-radius: 0px;
    padding-left: 2px;
    font-weight: 600;
}}
QToolButton#railButton:focus {{
    border: 1px solid {t["accent_border"]};
    border-radius: {RADIUS["sm"]}px;
}}

/* ======================================================
   Typography helpers
   ====================================================== */
QLabel#panelTitle {{
    color: {t["text_faint"]};
    font-size: 8pt;
    font-weight: 600;
    letter-spacing: 0.7px;
    text-transform: uppercase;
}}
QLabel#emptyState {{
    color: {t["text_faint"]};
    font-size: 9pt;
    line-height: 1.5;
}}
QLabel#emptyHero {{
    color: {t["text"]};
    font-size: 12pt;
    font-weight: 600;
}}
QLabel#emptySub {{
    color: {t["text_muted"]};
    font-size: 9pt;
    line-height: 1.5;
}}
QLabel#shortcutChip {{
    background: {t["surface_alt"]};
    color: {t["text_muted"]};
    border: 1px solid {t["border"]};
    border-radius: {RADIUS["xs"]}px;
    padding: 2px 7px;
    font-family: {MONO_STACK};
    font-size: 8pt;
}}
QLabel#contextKey {{
    color: {t["text_faint"]};
    font-size: 7pt;
    font-weight: 600;
    letter-spacing: 0.6px;
    text-transform: uppercase;
}}
QLabel#contextValue {{
    color: {t["text"]};
    font-size: 9pt;
}}
QLabel#contextSubtitle {{
    color: {t["text_muted"]};
    font-size: 8pt;
}}
QLabel#contextNote {{
    color: {t["text_muted"]};
    font-size: 8pt;
    padding: 9px 11px;
    background: {t["surface_alt"]};
    border: 1px solid {t["border"]};
    border-radius: {RADIUS["md"]}px;
}}

/* Cards */
QFrame#emptyStateCard, QFrame#welcomeCard {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {t["surface_alt"]}, stop:0.35 {t["surface"]}, stop:1 {t["panel"]});
    border: 1px solid {t["border"]};
    border-top-color: {t["border_strong"]};
    border-radius: {RADIUS["lg"]}px;
}}
QFrame#resultCard, QFrame#taskCard, QFrame#approvalCard {{
    background: {t["surface"]};
    border: 1px solid {t["border"]};
    border-radius: {RADIUS["lg"]}px;
}}
QFrame#taskCard {{
    border-color: {_rgba(t["accent"], 0.45)};
    background: {accent_subtle};
}}
QFrame#resultCard {{
    border-color: {_rgba(t["success"], 0.42)};
}}
QFrame#approvalCard {{
    border: 1px solid {_rgba(t["warning"], 0.55)};
    background: {t["surface"]};
}}
QLabel#taskDot {{
    color: {t["accent"]};
    font-size: 9pt;
}}
QLabel#taskTitleLabel {{
    color: {t["text"]};
    font-weight: 600;
    font-size: 10pt;
}}
QLabel#taskMeta {{
    color: {t["text_muted"]};
    font-size: 8pt;
}}
QLabel#resultCheck {{
    color: {t["success"]};
    font-size: 11pt;
    font-weight: 700;
}}
QLabel#resultTitle {{
    color: {t["text"]};
    font-weight: 600;
    font-size: 10pt;
}}
QLabel#approvalIcon {{
    color: {t["warning"]};
    font-size: 13pt;
}}
QLabel#approvalTitle {{
    font-weight: 600;
    color: {t["warning"]};
    font-size: 10pt;
}}

/* Activity rows */
QFrame#activityRow {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {t["surface_alt"]}, stop:1 {t["surface"]});
    border: 1px solid {t["border"]};
    border-top-color: {top_bevel};
    border-radius: {RADIUS["md"]}px;
}}
QLabel#activityTitle {{
    color: {t["text"]};
    font-weight: 500;
    font-size: 9pt;
}}
QLabel#activityDetail {{
    color: {t["text_muted"]};
    font-size: 8pt;
}}
QLabel#activityTime {{
    color: {t["text_faint"]};
    font-family: {MONO_STACK};
    font-size: 8pt;
    background: {t["surface_alt"]};
    border-radius: {RADIUS["xs"]}px;
    padding: 1px 6px;
}}

/* ======================================================
   Chat / AI panel
   ====================================================== */
QWidget#chatComposerWrapper {{
    background: {t["bg"]};
    border-top: 1px solid {t["border"]};
}}
QFrame#chatComposer {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {t["surface"]}, stop:1 {t["chat_composer_bg"]});
    border: 1px solid {t["border_strong"]};
    border-top-color: {_rgba("#ffffff", 0.12) if not is_light else t["border_strong"]};
    border-radius: {RADIUS["lg"]}px;
}}
QFrame#chatComposer:focus-within {{
    border-color: {t["accent"]};
}}
QScrollArea#chatScroll, QScrollArea#chatScroll::viewport, QWidget#chatBody {{
    background: {t["bg"]};
    border: none;
}}
QPlainTextEdit#chatInput {{
    background: transparent;
    border: none;
    padding: 8px 6px;
    selection-background-color: {t["selection"]};
    font-size: 10pt;
    line-height: 1.5;
}}
QLabel#chatHint {{
    color: {t["text_faint"]};
    font-size: 8pt;
}}

/* Message rows & avatars */
QFrame#messageRow {{
    background: transparent;
    border: none;
}}
QLabel#msgAvatar {{
    border-radius: 14px;
    font-size: 9pt;
    font-weight: 700;
}}
QLabel#msgAvatar[kind="user"] {{
    background: {accent_tint};
    color: {t["accent_soft"]};
    border: 1px solid {_rgba(t["accent"], 0.35)};
}}
QLabel#msgAvatar[kind="assistant"] {{
    background: {success_tint};
    color: {t["success"]};
    border: 1px solid {_rgba(t["success"], 0.35)};
}}
QLabel#msgAvatar[kind="tool"] {{
    background: {muted_tint};
    color: {t["text_muted"]};
    border: 1px solid {t["border"]};
}}
QLabel#msgAvatar[kind="error"] {{
    background: {error_tint};
    color: {t["error"]};
    border: 1px solid {_rgba(t["error"], 0.35)};
}}

QFrame#messageBubble {{
    border-radius: {RADIUS["lg"]}px;
    border: 1px solid transparent;
}}
QFrame#messageBubble[kind="user"] {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {t["chat_user_bg"]}, stop:1 {t["surface"]});
    border-color: {t["chat_user_border"]};
}}
QFrame#messageBubble[kind="assistant"] {{
    background: transparent;
    border-color: transparent;
}}
QFrame#messageBubble[kind="tool"] {{
    background: {t["chat_tool_bg"]};
    border-color: {t["chat_tool_border"]};
    border-radius: {RADIUS["sm"]}px;
}}
QFrame#messageBubble[kind="error"] {{
    background: {error_tint};
    border-color: {_rgba(t["error"], 0.55)};
}}

QLabel#messageAuthor {{
    color: {t["text_faint"]};
    font-size: 8pt;
    font-weight: 600;
    letter-spacing: 0.4px;
    text-transform: uppercase;
}}
QLabel#messageTime {{
    color: {t["text_faint"]};
    font-size: 8pt;
    font-family: {MONO_STACK};
}}
QLabel#messageBody {{
    color: {t["text"]};
    font-size: 9pt;
    line-height: 1.6;
}}
QLabel#toolSummary {{
    color: {t["text_muted"]};
    font-size: 8pt;
    font-family: {MONO_STACK};
}}

/* Inline code blocks */
QFrame#codeBlock {{
    background: {t["surface_alt"]};
    border: 1px solid {t["border"]};
    border-top-color: {t["border_strong"]};
    border-radius: {RADIUS["md"]}px;
}}
QLabel#codeBlockTitle {{
    color: {t["text_muted"]};
    font-size: 8pt;
    font-family: {MONO_STACK};
    font-weight: 500;
}}
QFrame#codeBlockTitleBar {{
    background: {t["sidebar"]};
    border-bottom: 1px solid {t["border"]};
    border-top-left-radius: {RADIUS["md"]}px;
    border-top-right-radius: {RADIUS["md"]}px;
}}
QFrame#codeBlock QTextEdit {{
    background: {t["editor_bg"]};
    border: none;
    color: {t["text"]};
    font-family: {MONO_STACK};
    font-size: 9pt;
    padding: 10px;
}}

/* Activity state borders */
QFrame#activityRow[state="run"] {{ border-color: {_rgba(t["accent"], 0.45)}; }}
QFrame#activityRow[state="done"] {{ border-color: {_rgba(t["success"], 0.40)}; }}
QFrame#activityRow[state="fail"] {{ border-color: {_rgba(t["error"], 0.50)}; }}
QFrame#activityRow[state="wait"] {{ border-color: {_rgba(t["warning"], 0.50)}; }}

/* ======================================================
   Context sidebar extras
   ====================================================== */
QLabel#contextIconBadge {{
    color: {t["accent_soft"]};
    background: {accent_subtle};
    border: 1px solid {_rgba(t["accent"], 0.25)};
    border-radius: {RADIUS["sm"]}px;
    font-size: 11pt;
    min-width: 26px;
    max-width: 26px;
    min-height: 26px;
    max-height: 26px;
    qproperty-alignment: AlignCenter;
}}
QFrame#contextDivider {{
    color: {t["border"]};
    background: {t["border"]};
    max-height: 1px;
    min-height: 1px;
    border: none;
}}
QWidget#contextRow {{ background: transparent; }}

/* ======================================================
   Settings workspace & Dialogs
   ====================================================== */
QListWidget#settingsNavigation {{
    background: {t["surface"]};
    border: 1px solid {t["border"]};
    border-radius: {RADIUS["lg"]}px;
    padding: 6px;
}}
QListWidget#settingsNavigation::item {{
    padding: 10px 14px;
    border-radius: {RADIUS["sm"]}px;
    margin: 2px 2px;
    font-size: 9pt;
    font-weight: 500;
    color: {t["text_muted"]};
}}
QListWidget#settingsNavigation::item:selected {{
    background: {t["selection"]};
    color: {t["text"]};
    font-weight: 600;
}}
QListWidget#settingsNavigation::item:hover:!selected {{
    background: {t["surface_alt"]};
    color: {t["text"]};
}}
QLabel#settingsHeading {{
    font-size: 15pt;
    font-weight: 700;
    color: {t["text"]};
    padding-bottom: 2px;
}}
QLabel#dialogTitle {{
    font-size: 12pt;
    font-weight: 700;
    color: {t["text"]};
}}
QLabel#mutedLabel {{
    color: {t["text_muted"]};
    font-size: 9pt;
}}
QLabel#branchBadge {{
    background: {accent_subtle};
    color: {t["accent_soft"]};
    border: 1px solid {_rgba(t["accent"], 0.30)};
    border-radius: {RADIUS["sm"]}px;
    padding: 3px 9px;
    font-family: {MONO_STACK};
    font-size: 8pt;
    font-weight: 600;
}}
QFrame#settingsPage {{
    background: transparent;
}}
QFrame#dialogHeader {{
    background: {t["sidebar"]};
    border-bottom: 1px solid {t["border"]};
}}
QFrame#paletteContainer {{
    background: {t["surface"]};
    border: 1px solid {t["border_strong"]};
    border-radius: {RADIUS["lg"]}px;
}}
QLineEdit#paletteInput {{
    background: {t["surface_alt"]};
    border: 1px solid {t["border"]};
    border-radius: {RADIUS["md"]}px;
    padding: 9px 14px;
    font-size: 10pt;
}}
QLineEdit#paletteInput:focus {{
    border-color: {t["accent"]};
    background: {t["bg"]};
}}
QListWidget#paletteList {{
    background: transparent;
    border: none;
    padding: 2px;
}}
QListWidget#paletteList::item {{
    padding: 8px 12px;
    border-radius: {RADIUS["sm"]}px;
    margin: 1px 0;
}}
QListWidget#paletteList::item:selected {{
    background: {t["selection"]};
    color: {t["text"]};
}}
{cyber_extra}
"""