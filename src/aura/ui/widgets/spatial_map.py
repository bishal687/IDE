"""Native PySide6 3D Isometric Spatial Architecture visualizer for KALI IDE."""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from aura.ui.qt import (
    QBrush,
    QColor,
    QComboBox,
    QFont,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPointF,
    QPolygonF,
    QPushButton,
    QRadialGradient,
    QSlider,
    Qt,
    QVBoxLayout,
    QWidget,
    Signal,
)
from aura.ui.theme.tokens import DARK as DEFAULT_TOKENS

_SKIP_DIRS = {
    ".git",
    "node_modules",
    "dist",
    "build",
    "__pycache__",
    ".venv",
    "venv",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".aura",
    ".vite",
    ".kilocode",
    ".workbuddy-ai",
    ".ideavo",
}


@dataclass(slots=True)
class SpatialModuleNode:
    """Single 3D module island projected around the central KALI core."""

    key: str
    label: str
    path: str
    entry_file: str
    kind: str  # "core" | "directory" | "file"
    x: float
    y: float
    z: float
    width: float
    depth: float
    height: float
    file_count: int = 1
    modified: bool = False
    children: list[str] = field(default_factory=list)


def scan_workspace_nodes(
    workspace_root: str | Path | None,
    git_modified_paths: set[str] | None = None,
) -> list[SpatialModuleNode]:
    """Scan workspace top-level modules and return 3D island descriptors."""
    modified_set = {p.replace("\\", "/") for p in (git_modified_paths or set())}
    core_node = SpatialModuleNode(
        key="__core__",
        label="KALI Runtime",
        path=str(workspace_root or ""),
        entry_file="",
        kind="core",
        x=0.0,
        y=0.0,
        z=0.0,
        width=1.45,
        depth=1.45,
        height=0.85,
        file_count=0,
        modified=False,
        children=["Ollama Local Inference", "Kilo Code ACP", "Agent Tools & Context"],
    )

    if not workspace_root:
        # Provide illustrative architectural modules when no workspace is open yet
        demo_specs = [
            ("ui", "UI Shell", 0.95, 6),
            ("agent", "Agent Runtime", 1.15, 5),
            ("ai", "AI Providers", 1.05, 8),
            ("integrations", "Ollama & Kilo", 1.10, 7),
            ("core", "Workspace Core", 0.85, 6),
            ("tests", "Verification", 0.75, 12),
        ]
        nodes = [core_node]
        for idx, (key, label, h, count) in enumerate(demo_specs):
            angle = (idx / len(demo_specs)) * math.tau - math.pi / 4
            radius = 3.1
            nodes.append(
                SpatialModuleNode(
                    key=key,
                    label=label,
                    path="",
                    entry_file="",
                    kind="directory",
                    x=math.cos(angle) * radius,
                    y=0.0,
                    z=math.sin(angle) * radius,
                    width=1.15,
                    depth=1.05,
                    height=h,
                    file_count=count,
                    modified=False,
                )
            )
        return nodes

    root = Path(workspace_root)
    if not root.exists():
        return [core_node]

    dirs: list[Path] = []
    root_files: list[Path] = []
    try:
        for entry in sorted(root.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower())):
            if entry.name.startswith(".") and entry.name not in {".env.example", ".kilocode"}:
                continue
            if entry.name in _SKIP_DIRS:
                continue
            if entry.is_dir():
                dirs.append(entry)
            elif entry.is_file():
                root_files.append(entry)
    except OSError:
        return [core_node]

    candidates: list[tuple[str, Path, str, int, list[str], str, bool]] = []
    for d in dirs[:7]:
        files: list[str] = []
        entry_file = ""
        is_mod = False
        try:
            for p in d.rglob("*"):
                if any(part in _SKIP_DIRS for part in p.parts):
                    continue
                if p.is_file():
                    rel = p.relative_to(root).as_posix()
                    files.append(rel)
                    if not entry_file and p.suffix in {".py", ".ts", ".tsx", ".js", ".md"}:
                        entry_file = str(p)
                    if rel in modified_set:
                        is_mod = True
                    if len(files) >= 80:
                        break
        except OSError:
            pass
        if not entry_file and files:
            entry_file = str(root / files[0])
        candidates.append(
            (d.name, d, "directory", max(1, len(files)), files[:6], entry_file, is_mod)
        )

    if root_files and len(candidates) < 8:
        root_names = [f.name for f in root_files[:6]]
        root_mod = any(f.name in modified_set for f in root_files)
        first_entry = str(
            next(
                (f for f in root_files if f.name in {"README.md", "pyproject.toml", "package.json", "server.ts"}),
                root_files[0],
            )
        )
        candidates.append(
            ("root_files", root, "file", len(root_files), root_names, first_entry, root_mod)
        )

    nodes = [core_node]
    total = max(1, len(candidates))
    core_node.file_count = sum(item[3] for item in candidates)

    for idx, (label, path_obj, kind, count, children, entry_file, is_mod) in enumerate(candidates):
        angle = (idx / total) * math.tau - math.pi / 3
        radius = 3.05 + (0.25 if idx % 2 else 0.0)
        norm_h = 0.52 + min(1.15, math.log1p(count) * 0.34)
        nodes.append(
            SpatialModuleNode(
                key=f"mod_{idx}_{label}",
                label=label if label != "root_files" else "Root Configs",
                path=str(path_obj),
                entry_file=entry_file,
                kind=kind,
                x=math.cos(angle) * radius,
                y=0.0,
                z=math.sin(angle) * radius,
                width=1.18,
                depth=1.08,
                height=norm_h,
                file_count=count,
                modified=is_mod,
                children=children,
            )
        )
    return nodes


class _SpatialCanvas(QWidget):
    """Custom QPainter 3D isometric canvas with orbit, zoom, explode, and hit testing."""

    node_selected = Signal(object)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setMinimumHeight(280)
        self._tokens: dict[str, Any] = DEFAULT_TOKENS
        self._finish = "Slate"
        self._nodes: list[SpatialModuleNode] = scan_workspace_nodes(None)
        self._model_text = "Ollama + Kilo ACP"
        self._yaw = 0.68
        self._pitch = 0.56
        self._zoom = 1.0
        self._explode = 0.0
        self._dragging = False
        self._press_pos = QPointF()
        self._last_pos = QPointF()
        self._hovered_key: str | None = None
        self._selected_key: str | None = "__core__"
        self._hit_regions: list[tuple[QPolygonF, SpatialModuleNode]] = []

    def set_tokens(self, tokens: dict[str, Any]) -> None:
        self._tokens = tokens
        self.update()

    def set_finish(self, finish: str) -> None:
        self._finish = finish
        self.update()

    def set_explode(self, value: float) -> None:
        self._explode = max(0.0, min(1.0, value))
        self.update()

    def reset_camera(self) -> None:
        self._yaw = 0.68
        self._pitch = 0.56
        self._zoom = 1.0
        self._explode = 0.0
        self.update()

    def set_workspace_data(
        self,
        nodes: list[SpatialModuleNode],
        *,
        model_text: str = "",
    ) -> None:
        self._nodes = nodes or scan_workspace_nodes(None)
        if model_text:
            self._model_text = model_text
        if self._selected_key not in {n.key for n in self._nodes}:
            self._selected_key = self._nodes[0].key if self._nodes else None
        self.update()
        selected = self.selected_node()
        if selected is not None:
            self.node_selected.emit(selected)

    def selected_node(self) -> SpatialModuleNode | None:
        for node in self._nodes:
            if node.key == self._selected_key:
                return node
        return self._nodes[0] if self._nodes else None

    def _finish_palette(self) -> dict[str, QColor]:
        t = self._tokens
        is_light = QColor(t["bg"]).lightness() > 140
        if self._finish == "Blueprint":
            return {
                "sky_top": QColor("#071324") if not is_light else QColor("#DCE8FA"),
                "sky_bot": QColor("#0B1D36") if not is_light else QColor("#ECF3FD"),
                "grid": QColor("#1D4E89") if not is_light else QColor("#A9C4E8"),
                "deck_top": QColor("#102A4C") if not is_light else QColor("#E7F0FC"),
                "deck_left": QColor("#0C203B") if not is_light else QColor("#CFDFF6"),
                "deck_right": QColor("#08162B") if not is_light else QColor("#B9D0EF"),
                "core_top": QColor("#2563EB"),
                "core_left": QColor("#1D4ED8"),
                "core_right": QColor("#1E3A8A"),
                "accent": QColor("#38BDF8"),
                "conduit": QColor("#38BDF8"),
                "rim": QColor("#7DD3FC"),
            }
        if self._finish == "Platinum":
            return {
                "sky_top": QColor(t["sidebar"]),
                "sky_bot": QColor(t["bg"]),
                "grid": QColor(t["border"]),
                "deck_top": QColor("#E2E8F0") if is_light else QColor("#263042"),
                "deck_left": QColor("#CBD5E1") if is_light else QColor("#1C2434"),
                "deck_right": QColor("#94A3B8") if is_light else QColor("#141A26"),
                "core_top": QColor(t["accent_soft"]),
                "core_left": QColor(t["accent"]),
                "core_right": QColor(t["accent"]).darker(145),
                "accent": QColor(t["accent"]),
                "conduit": QColor(t["accent_soft"]),
                "rim": QColor("#FFFFFF"),
            }
        # Default "Slate"
        return {
            "sky_top": QColor(t["sidebar"]),
            "sky_bot": QColor(t["bg"]),
            "grid": QColor(t["grid_color"]),
            "deck_top": QColor(t["surface_hover"]) if not is_light else QColor("#FFFFFF"),
            "deck_left": QColor(t["surface_alt"]) if not is_light else QColor("#E7ECF4"),
            "deck_right": QColor(t["surface"]) if not is_light else QColor("#D5DCE8"),
            "core_top": QColor(t["accent_soft"]),
            "core_left": QColor(t["accent"]),
            "core_right": QColor(t["accent"]).darker(150),
            "accent": QColor(t["accent_soft"]),
            "conduit": QColor(t["accent"]),
            "rim": QColor("#FFFFFF") if not is_light else QColor("#FFFFFF"),
        }

    def _project(self, x: float, y: float, z: float, cx: float, cy: float, scale: float) -> tuple[QPointF, float]:
        cos_y = math.cos(self._yaw)
        sin_y = math.sin(self._yaw)
        rx = x * cos_y - z * sin_y
        rz = x * sin_y + z * cos_y

        cos_p = math.cos(self._pitch)
        sin_p = math.sin(self._pitch)
        ry = y * cos_p - rz * sin_p
        depth = y * sin_p + rz * cos_p

        sx = cx + rx * scale
        sy = cy - ry * scale
        return QPointF(sx, sy), depth

    def _draw_box(
        self,
        painter: QPainter,
        x: float,
        y_base: float,
        z: float,
        w: float,
        d: float,
        h: float,
        cx: float,
        cy: float,
        scale: float,
        top_c: QColor,
        left_c: QColor,
        right_c: QColor,
        rim_c: QColor,
        border_c: QColor,
        highlight: bool = False,
    ) -> QPolygonF:
        hw = w * 0.5
        hd = d * 0.5
        y_top = y_base + h
        pts = {
            "t0": self._project(x - hw, y_top, z - hd, cx, cy, scale)[0],
            "t1": self._project(x + hw, y_top, z - hd, cx, cy, scale)[0],
            "t2": self._project(x + hw, y_top, z + hd, cx, cy, scale)[0],
            "t3": self._project(x - hw, y_top, z + hd, cx, cy, scale)[0],
            "b0": self._project(x - hw, y_base, z - hd, cx, cy, scale)[0],
            "b1": self._project(x + hw, y_base, z - hd, cx, cy, scale)[0],
            "b2": self._project(x + hw, y_base, z + hd, cx, cy, scale)[0],
            "b3": self._project(x - hw, y_base, z + hd, cx, cy, scale)[0],
        }
        # Pick the two front-facing side walls based on camera yaw
        # Camera view direction looks from +Z after rotation; compute projected outward normals
        side_faces = [
            ("b3", "b2", "t2", "t3", left_c, self._project(x, y_base, z + hd, cx, cy, scale)[1]),
            ("b2", "b1", "t1", "t2", right_c, self._project(x + hw, y_base, z, cx, cy, scale)[1]),
            ("b1", "b0", "t0", "t1", left_c, self._project(x, y_base, z - hd, cx, cy, scale)[1]),
            ("b0", "b3", "t3", "t0", right_c, self._project(x - hw, y_base, z, cx, cy, scale)[1]),
        ]
        # Draw back-to-front by face center depth
        side_faces.sort(key=lambda item: item[5])
        outline = QPen(border_c, 1.4 if highlight else 0.9)
        outline.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(outline)

        for k0, k1, k2, k3, col, _ in side_faces[2:]:
            poly = QPolygonF([pts[k0], pts[k1], pts[k2], pts[k3]])
            painter.setBrush(QBrush(col))
            painter.drawPolygon(poly)

        top_poly = QPolygonF([pts["t0"], pts["t1"], pts["t2"], pts["t3"]])
        top_grad = QLinearGradient(pts["t0"], pts["t2"])
        top_grad.setColorAt(0.0, top_c.lighter(112 if highlight else 106))
        top_grad.setColorAt(1.0, top_c)
        painter.setBrush(QBrush(top_grad))
        painter.drawPolygon(top_poly)

        # Specular rim along top edge
        rim_pen = QPen(rim_c, 1.5 if highlight else 1.0)
        painter.setPen(rim_pen)
        painter.drawLine(pts["t0"], pts["t1"])
        painter.drawLine(pts["t3"], pts["t0"])
        return top_poly

    def paintEvent(self, _event) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w = float(self.width())
        h = float(self.height())
        pal = self._finish_palette()
        t = self._tokens

        # Sky / studio gradient backdrop
        bg_grad = QLinearGradient(0, 0, 0, h)
        bg_grad.setColorAt(0.0, pal["sky_top"])
        bg_grad.setColorAt(1.0, pal["sky_bot"])
        painter.fillRect(self.rect(), QBrush(bg_grad))

        cx = w * 0.5
        cy = h * 0.54
        scale = min(w, h) * 0.105 * self._zoom

        # Subtle radial studio glow under core
        glow_center, _ = self._project(0.0, 0.0, 0.0, cx, cy, scale)
        glow = QRadialGradient(glow_center, scale * 4.4)
        glow_col = QColor(pal["accent"])
        glow_col.setAlpha(44)
        glow.setColorAt(0.0, glow_col)
        glow.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.fillRect(self.rect(), QBrush(glow))

        # Architectural isometric reference grid
        grid_pen = QPen(pal["grid"], 1.0)
        grid_col = QColor(pal["grid"])
        grid_col.setAlpha(95)
        grid_pen.setColor(grid_col)
        painter.setPen(grid_pen)
        for g in range(-4, 5):
            p_a, _ = self._project(float(g), -0.05, -4.0, cx, cy, scale)
            p_b, _ = self._project(float(g), -0.05, 4.0, cx, cy, scale)
            painter.drawLine(p_a, p_b)
            p_c, _ = self._project(-4.0, -0.05, float(g), cx, cy, scale)
            p_d, _ = self._project(4.0, -0.05, float(g), cx, cy, scale)
            painter.drawLine(p_c, p_d)

        # Compute exploded coordinates and sort back-to-front
        positioned: list[tuple[SpatialModuleNode, float, float, float, float]] = []
        for node in self._nodes:
            spread = 1.0 + self._explode * 0.48
            nx = node.x * spread if node.kind != "core" else 0.0
            nz = node.z * spread if node.kind != "core" else 0.0
            ny = (0.35 * self._explode) if node.kind == "core" else 0.0
            _, depth = self._project(nx, ny, nz, cx, cy, scale)
            positioned.append((node, nx, ny, nz, depth))

        # Draw curved optical conduits from Core to each module before boxes
        core_pos = self._project(0.0, 0.35 * self._explode + 0.18, 0.0, cx, cy, scale)[0]
        for node, nx, ny, nz, _ in positioned:
            if node.kind == "core":
                continue
            target_pos, _ = self._project(nx, ny + 0.14, nz, cx, cy, scale)
            is_active = node.key in (self._selected_key, self._hovered_key)
            conduit_col = QColor(t["warning"] if node.modified else pal["conduit"])
            conduit_col.setAlpha(210 if is_active else 115)
            c_pen = QPen(conduit_col, 2.0 if is_active else 1.2)
            painter.setPen(c_pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            path = QPainterPath(core_pos)
            mid_x = (core_pos.x() + target_pos.x()) * 0.5
            mid_y = min(core_pos.y(), target_pos.y()) - scale * 0.35
            path.quadTo(QPointF(mid_x, mid_y), target_pos)
            painter.drawPath(path)

        # Draw 3D module islands sorted back-to-front
        positioned.sort(key=lambda item: item[4])
        self._hit_regions = []
        label_queue: list[tuple[QPointF, SpatialModuleNode, bool]] = []

        for node, nx, ny, nz, _ in positioned:
            is_selected = node.key == self._selected_key
            is_hovered = node.key == self._hovered_key
            highlight = is_selected or is_hovered
            if node.kind == "core":
                # Base plinth
                base_poly = self._draw_box(
                    painter,
                    nx,
                    ny,
                    nz,
                    node.width + 0.35,
                    node.depth + 0.35,
                    0.22,
                    cx,
                    cy,
                    scale,
                    pal["deck_top"],
                    pal["deck_left"],
                    pal["deck_right"],
                    pal["rim"],
                    pal["accent"] if highlight else QColor(t["border_strong"]),
                    highlight=highlight,
                )
                # Core tower
                top_poly = self._draw_box(
                    painter,
                    nx,
                    ny + 0.24 + self._explode * 0.25,
                    nz,
                    node.width * 0.72,
                    node.depth * 0.72,
                    node.height,
                    cx,
                    cy,
                    scale,
                    pal["core_top"],
                    pal["core_left"],
                    pal["core_right"],
                    QColor("#FFFFFF"),
                    pal["rim"] if highlight else QColor(t["accent_border"]),
                    highlight=highlight,
                )
                self._hit_regions.append((base_poly.united(top_poly), node))
                anchor, _ = self._project(nx, ny + node.height + 0.55 + self._explode * 0.25, nz, cx, cy, scale)
                label_queue.append((anchor, node, highlight))
            else:
                border_c = (
                    QColor(t["warning"])
                    if node.modified
                    else (pal["accent"] if highlight else QColor(t["border_strong"]))
                )
                deck_poly = self._draw_box(
                    painter,
                    nx,
                    ny,
                    nz,
                    node.width,
                    node.depth,
                    0.18,
                    cx,
                    cy,
                    scale,
                    pal["deck_top"],
                    pal["deck_left"],
                    pal["deck_right"],
                    pal["rim"],
                    border_c,
                    highlight=highlight,
                )
                # File monolith column on deck
                mono_top_c = QColor(t["warning"]) if node.modified else pal["core_top"]
                mono_left_c = QColor(t["warning"]).darker(125) if node.modified else pal["core_left"]
                mono_right_c = QColor(t["warning"]).darker(160) if node.modified else pal["core_right"]
                tower_poly = self._draw_box(
                    painter,
                    nx,
                    ny + 0.19 + self._explode * 0.2,
                    nz,
                    node.width * 0.48,
                    node.depth * 0.48,
                    node.height,
                    cx,
                    cy,
                    scale,
                    mono_top_c,
                    mono_left_c,
                    mono_right_c,
                    QColor("#FFFFFF"),
                    border_c,
                    highlight=highlight,
                )
                self._hit_regions.append((deck_poly.united(tower_poly), node))
                anchor, _ = self._project(nx, ny + node.height + 0.36 + self._explode * 0.2, nz, cx, cy, scale)
                label_queue.append((anchor, node, highlight))

        # Draw crisp foreground labels after all geometry
        title_font = QFont("Plus Jakarta Sans", 9, QFont.Weight.DemiBold)
        sub_font = QFont("JetBrains Mono", 8)
        for anchor, node, highlight in label_queue:
            painter.setFont(title_font)
            metrics = painter.fontMetrics()
            text = node.label
            tw = metrics.horizontalAdvance(text) + 14
            box_h = 22
            bx = anchor.x() - tw * 0.5
            by = anchor.y() - box_h - 4
            pill_bg = QColor(t["surface"])
            pill_bg.setAlpha(232)
            pill_border = QColor(t["warning"] if node.modified else (t["accent"] if highlight else t["border_strong"]))
            painter.setPen(QPen(pill_border, 1.2 if highlight else 0.9))
            painter.setBrush(QBrush(pill_bg))
            painter.drawRoundedRect(int(bx), int(by), int(tw), box_h, 6, 6)
            painter.setPen(QColor(t["text"]))
            painter.drawText(int(bx), int(by), int(tw), box_h, Qt.AlignmentFlag.AlignCenter, text)

            if node.kind == "core":
                painter.setFont(sub_font)
                painter.setPen(QColor(t["text_muted"]))
                painter.drawText(
                    int(anchor.x() - 120),
                    int(by + box_h + 2),
                    240,
                    16,
                    Qt.AlignmentFlag.AlignCenter,
                    self._model_text[:34],
                )

    def _hit_test(self, pos: QPointF) -> SpatialModuleNode | None:
        for poly, node in reversed(self._hit_regions):
            if poly.containsPoint(pos, Qt.FillRule.OddEvenFill):
                return node
        return None

    def mousePressEvent(self, event) -> None:  # noqa: N802 (Qt API)
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = True
            self._press_pos = event.position()
            self._last_pos = event.position()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802 (Qt API)
        pos = event.position()
        if self._dragging:
            dx = pos.x() - self._last_pos.x()
            dy = pos.y() - self._last_pos.y()
            self._last_pos = pos
            self._yaw += dx * 0.01
            self._pitch = max(0.22, min(1.25, self._pitch + dy * 0.008))
            self.update()
            return
        hit = self._hit_test(pos)
        new_hover = hit.key if hit else None
        if new_hover != self._hovered_key:
            self._hovered_key = new_hover
            self.setCursor(Qt.CursorShape.PointingHandCursor if hit else Qt.CursorShape.OpenHandCursor)
            self.update()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 (Qt API)
        if event.button() == Qt.MouseButton.LeftButton:
            pos = event.position()
            dist = math.hypot(pos.x() - self._press_pos.x(), pos.y() - self._press_pos.y())
            self._dragging = False
            if dist < 5.0:
                hit = self._hit_test(pos)
                if hit is not None:
                    self._selected_key = hit.key
                    self.node_selected.emit(hit)
                    self.update()

    def wheelEvent(self, event) -> None:  # noqa: N802 (Qt API)
        delta = event.angleDelta().y()
        if delta:
            step = 1.08 if delta > 0 else 0.92
            self._zoom = max(0.55, min(1.85, self._zoom * step))
            self.update()


class SpatialArchitectureWidget(QWidget):
    """Full 3D Isometric Spatial Architecture inspector with controls and file opener."""

    file_open_requested = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._tokens: dict[str, Any] = DEFAULT_TOKENS
        self._workspace_root = ""
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Controls strip
        ctrl_bar = QFrame()
        ctrl_bar.setObjectName("panelToolbar")
        ctrl = QHBoxLayout(ctrl_bar)
        ctrl.setContentsMargins(12, 6, 12, 6)
        ctrl.setSpacing(8)

        ctrl.addWidget(QLabel("Finish"))
        self.finish_combo = QComboBox()
        self.finish_combo.setObjectName("headerPill")
        self.finish_combo.addItems(["Slate", "Platinum", "Blueprint"])
        self.finish_combo.currentTextChanged.connect(self._on_finish_changed)
        ctrl.addWidget(self.finish_combo)

        ctrl.addWidget(QLabel("Explode"))
        self.explode_slider = QSlider(Qt.Orientation.Horizontal)
        self.explode_slider.setRange(0, 100)
        self.explode_slider.setValue(0)
        self.explode_slider.setFixedWidth(90)
        self.explode_slider.valueChanged.connect(lambda v: self.canvas.set_explode(v / 100.0))
        ctrl.addWidget(self.explode_slider)

        ctrl.addStretch(1)
        reset_btn = QPushButton("Reset View")
        reset_btn.setObjectName("compactButton")
        reset_btn.setProperty("secondary", True)
        reset_btn.clicked.connect(self._reset_view)
        ctrl.addWidget(reset_btn)
        layout.addWidget(ctrl_bar)

        self.canvas = _SpatialCanvas(self)
        self.canvas.node_selected.connect(self._on_node_selected)
        layout.addWidget(self.canvas, 1)

        # Bottom inspector strip
        inspector = QFrame()
        inspector.setObjectName("panelCard")
        insp = QHBoxLayout(inspector)
        insp.setContentsMargins(12, 8, 12, 8)
        insp.setSpacing(10)

        info_col = QVBoxLayout()
        info_col.setContentsMargins(0, 0, 0, 0)
        info_col.setSpacing(2)
        self.sel_title = QLabel("KALI Runtime")
        self.sel_title.setObjectName("taskTitleLabel")
        info_col.addWidget(self.sel_title)
        self.sel_detail = QLabel("Drag to orbit · Scroll to zoom · Click a module island to inspect")
        self.sel_detail.setObjectName("mutedLabel")
        self.sel_detail.setWordWrap(True)
        info_col.addWidget(self.sel_detail)
        insp.addLayout(info_col, 1)

        self.open_btn = QPushButton("Open in Editor")
        self.open_btn.setObjectName("compactButton")
        self.open_btn.setProperty("primary", True)
        self.open_btn.setEnabled(False)
        self.open_btn.clicked.connect(self._open_selected_entry)
        insp.addWidget(self.open_btn)

        box = QWidget()
        box_lay = QVBoxLayout(box)
        box_lay.setContentsMargins(10, 8, 10, 10)
        box_lay.addWidget(inspector)
        layout.addWidget(box)

        self._active_entry_file = ""

    def apply_theme(self, tokens: dict[str, Any]) -> None:
        self._tokens = tokens
        self.canvas.set_tokens(tokens)

    def set_workspace(
        self,
        workspace_root: str | Path | None,
        *,
        git_modified_paths: set[str] | None = None,
        model_text: str = "",
    ) -> None:
        self._workspace_root = str(workspace_root or "")
        nodes = scan_workspace_nodes(workspace_root, git_modified_paths)
        self.canvas.set_workspace_data(nodes, model_text=model_text)

    def _on_finish_changed(self, text: str) -> None:
        self.canvas.set_finish(text)

    def _reset_view(self) -> None:
        self.explode_slider.setValue(0)
        self.canvas.reset_camera()

    def _on_node_selected(self, node: SpatialModuleNode) -> None:
        self._active_entry_file = node.entry_file
        self.sel_title.setText(node.label)
        if node.kind == "core":
            self.sel_detail.setText(
                f"Central Orchestrator · {node.file_count} workspace files indexed · "
                "Drag to orbit, scroll to zoom"
            )
            self.open_btn.setEnabled(False)
        else:
            status = "Git modified" if node.modified else "Clean"
            preview_children = ", ".join(Path(c).name for c in node.children[:4])
            extra = f" · Files: {preview_children}" if preview_children else ""
            self.sel_detail.setText(f"{node.file_count} files · {status}{extra}")
            self.open_btn.setEnabled(bool(node.entry_file))

    def _open_selected_entry(self) -> None:
        if self._active_entry_file:
            self.file_open_requested.emit(self._active_entry_file)
