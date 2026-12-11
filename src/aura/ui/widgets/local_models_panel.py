"""Local Ollama model-center panel.

Runs Ollama operations off the UI thread and exposes install/start/pull/delete
controls. No silent installs or model downloads.
"""
from __future__ import annotations

import shlex
import threading
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from aura.ai.model_capabilities import ModelCapabilityStore
from aura.ai.model_catalog import recommend_profiles
from aura.ai.model_manager import ModelManager
from aura.ai.tool_call_validation import validate_tool_call_sync
from aura.core.compatibility import build_compatibility_report
from aura.core.config import AppConfig
from aura.core.hardware import detect_hardware
from aura.integrations.kilo_config import (
    KiloConfigManager,
    default_global_config_path,
    default_project_config_path,
    discover_rules,
    discover_skills,
    read_rule_file,
    save_rule_file,
)
from aura.integrations.ollama_runtime import OllamaRuntimeManager
from aura.ui.qt import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFont,
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSpinBox,
    Qt,
    QTimer,
    QVBoxLayout,
    QWidget,
    Signal,
    Slot,
)
from aura.ui.widgets.primitives import SectionHeader


class _WorkerSignals(QWidget):
    # Separate QObject-like signal carrier not needed; use panel signals.
    pass


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


class LocalModelsPanel(QWidget):
    status_changed = Signal(str)
    model_selected = Signal(str)
    base_url_changed = Signal(str)
    models_discovered = Signal(object)
    _pull_progress = Signal(int, str)
    _pull_done = Signal(str, str, bool)  # name, error, cancelled
    _refresh_done = Signal(object, str)  # payload, error

    def __init__(self, parent: QWidget | None = None, *, capability_store: ModelCapabilityStore | None = None) -> None:
        super().__init__(parent)
        self._mgr = OllamaRuntimeManager()
        self._caps = capability_store or ModelCapabilityStore()
        self._pull_cancel = threading.Event()
        self._pulling = False
        self._refreshing = False
        self._workspace_root = ""
        self._build_ui()
        self._refresh_done.connect(self._on_refresh_done)
        self.refresh()

    def _build_ui(self) -> None:
        self._pull_progress.connect(self._on_pull_progress)
        self._pull_done.connect(self._on_pull_done)
        outer_layout = QVBoxLayout(self)
        outer_layout.setContentsMargins(0, 0, 0, 0)
        outer_layout.setSpacing(0)

        toolbar = QWidget()
        toolbar.setObjectName("panelToolbar")
        tb = QHBoxLayout(toolbar)
        tb.setContentsMargins(14, 8, 14, 8)
        tb.setSpacing(8)
        tb.addWidget(SectionHeader("Local Models"))
        tb.addStretch(1)
        outer_layout.addWidget(toolbar)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(14, 12, 14, 14)
        layout.setSpacing(12)

        intro = QLabel(
            "Manage local Ollama runtime and models. "
            "Kali never installs software or downloads models without confirmation."
        )
        intro.setWordWrap(True)
        intro.setObjectName("mutedLabel")
        layout.addWidget(intro)

        status_group = QGroupBox("Ollama runtime")
        status_layout = QVBoxLayout(status_group)
        status_layout.setSpacing(6)
        self.status_label = QLabel("Not checked")
        self.status_label.setWordWrap(True)
        status_layout.addWidget(self.status_label)
        self.kilo_label = QLabel("Kilo: not checked")
        self.kilo_label.setWordWrap(True)
        status_layout.addWidget(self.kilo_label)
        self.hardware_label = QLabel("")
        self.hardware_label.setWordWrap(True)
        status_layout.addWidget(self.hardware_label)
        self.running_label = QLabel("Loaded models: unknown")
        self.running_label.setWordWrap(True)
        status_layout.addWidget(self.running_label)
        self.compat_label = QLabel("Compatibility: not checked")
        self.compat_label.setWordWrap(True)
        status_layout.addWidget(self.compat_label)
        self.kilo_config_label = QLabel("Kilo config: not checked")
        self.kilo_config_label.setWordWrap(True)
        status_layout.addWidget(self.kilo_config_label)

        url_row = QHBoxLayout()
        url_row.setSpacing(6)
        url_row.addWidget(QLabel("Ollama URL"))
        self.base_url_edit = QLineEdit(self._mgr.base_url)
        self.base_url_edit.setPlaceholderText("http://127.0.0.1:11434")
        url_row.addWidget(self.base_url_edit, 1)
        self.apply_url_btn = QPushButton("Apply URL")
        self.apply_url_btn.setObjectName("compactButton")
        self.apply_url_btn.setProperty("secondary", True)
        self.apply_url_btn.clicked.connect(self.apply_base_url)
        url_row.addWidget(self.apply_url_btn)
        status_layout.addLayout(url_row)

        row = QHBoxLayout()
        row.setSpacing(6)
        self.refresh_btn = QPushButton("Refresh")
        self.refresh_btn.clicked.connect(self.refresh)
        self.start_btn = QPushButton("Start Ollama")
        self.start_btn.clicked.connect(self.start_ollama)
        self.stop_btn = QPushButton("Stop (Kali-managed)")
        self.stop_btn.clicked.connect(self.stop_ollama)
        self.install_help_btn = QPushButton("Install guidance")
        self.install_help_btn.clicked.connect(self.show_install_guidance)
        self.adopt_btn = QPushButton("Adopt as observed")
        self.adopt_btn.clicked.connect(self.adopt_external_service)
        self.clear_state_btn = QPushButton("Clear stale state")
        self.clear_state_btn.clicked.connect(self.clear_stale_state)
        self.use_free_kilo_btn = QPushButton("Use Free Kilo")
        self.use_free_kilo_btn.setToolTip("Route chat to Kilo CLI zero-cost free model")
        self.use_free_kilo_btn.clicked.connect(self._use_free_kilo)
        self.use_best_local_btn = QPushButton("Select Best Local")
        self.use_best_local_btn.setToolTip("Select the best compatible installed Ollama coding model")
        self.use_best_local_btn.clicked.connect(self._select_best_local)
        for b in (
            self.refresh_btn,
            self.start_btn,
            self.stop_btn,
            self.install_help_btn,
            self.adopt_btn,
            self.clear_state_btn,
            self.use_free_kilo_btn,
            self.use_best_local_btn,
        ):
            b.setObjectName("compactButton")
            if b is self.stop_btn:
                b.setProperty("danger", True)
            elif b is self.use_free_kilo_btn:
                b.setProperty("primary", True)
            else:
                b.setProperty("secondary", True)
            row.addWidget(b)
        row.addStretch()
        status_layout.addLayout(row)
        layout.addWidget(status_group)

        models_group = QGroupBox("Installed models")
        models_layout = QVBoxLayout(models_group)
        models_layout.setSpacing(8)
        self.models_list = QListWidget()
        self.models_list.setMinimumHeight(130)
        self.models_list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        models_layout.addWidget(self.models_list)
        mrow = QHBoxLayout()
        mrow.setSpacing(6)
        self.use_btn = QPushButton("Use in KALI")
        self.use_btn.clicked.connect(self._emit_selected)
        self.kilo_btn = QPushButton("Apply to Kilo config")
        self.kilo_btn.clicked.connect(self.apply_to_kilo)
        self.inspect_btn = QPushButton("Inspect")
        self.inspect_btn.clicked.connect(self.inspect_selected)
        self.smoke_btn = QPushButton("Smoke test")
        self.smoke_btn.clicked.connect(self.smoke_test_selected)
        self.validate_btn = QPushButton("Validate tool calls")
        self.validate_btn.clicked.connect(self.validate_tool_calls_selected)
        self.load_btn = QPushButton("Load")
        self.load_btn.clicked.connect(self.load_selected)
        self.unload_btn = QPushButton("Unload")
        self.unload_btn.clicked.connect(self.unload_selected)
        self.delete_btn = QPushButton("Delete selected")
        self.delete_btn.clicked.connect(self.delete_selected)
        for b in (
            self.use_btn,
            self.kilo_btn,
            self.inspect_btn,
            self.smoke_btn,
            self.validate_btn,
            self.load_btn,
            self.unload_btn,
            self.delete_btn,
        ):
            b.setObjectName("compactButton")
            if b is self.use_btn:
                b.setProperty("primary", True)
            elif b is self.delete_btn:
                b.setProperty("danger", True)
            else:
                b.setProperty("secondary", True)
            mrow.addWidget(b)
        mrow.addStretch()
        models_layout.addLayout(mrow)

        mrow2 = QHBoxLayout()
        mrow2.setSpacing(6)
        self.keep_alive_combo = QComboBox()
        self.keep_alive_combo.addItem("5m", "5m")
        self.keep_alive_combo.addItem("10m", "10m")
        self.keep_alive_combo.addItem("30m", "30m")
        self.keep_alive_combo.addItem("1h", "1h")
        self.keep_alive_combo.addItem("Always (-1)", "-1")
        self.keep_alive_combo.setCurrentIndex(1)
        self.keep_alive_combo.setToolTip("Keep-alive duration when loading a model into Ollama memory")
        self.copy_btn = QPushButton("Copy / Alias")
        self.copy_btn.clicked.connect(self.copy_selected)
        self.create_model_btn = QPushButton("Create / Modelfile")
        self.create_model_btn.clicked.connect(self.create_custom_model)
        self.embed_btn = QPushButton("Embed test")
        self.embed_btn.clicked.connect(self.embed_test_selected)
        mrow2.addWidget(QLabel("Keep-alive"))
        mrow2.addWidget(self.keep_alive_combo)
        for b in (self.copy_btn, self.create_model_btn, self.embed_btn):
            b.setObjectName("compactButton")
            b.setProperty("secondary", True)
            mrow2.addWidget(b)
        mrow2.addStretch()
        models_layout.addLayout(mrow2)

        role_row = QHBoxLayout()
        role_row.setSpacing(8)
        self.role_combo = QComboBox()
        self.role_combo.addItem("Coding agent", "coding_agent")
        self.role_combo.addItem("Fast assistant", "fast_assistant")
        self.role_combo.addItem("Code review", "code_review")
        self.role_combo.addItem("Prompt enhancement", "prompt_enhancement")
        self.role_combo.addItem("Documentation", "documentation")
        self.assign_role_btn = QPushButton("Assign selected to role")
        self.assign_role_btn.setObjectName("compactButton")
        self.assign_role_btn.setProperty("secondary", True)
        self.assign_role_btn.clicked.connect(self._assign_role_clicked)
        role_row.addWidget(QLabel("Role"))
        role_row.addWidget(self.role_combo)
        role_row.addWidget(self.assign_role_btn)
        role_row.addStretch()
        models_layout.addLayout(role_row)

        cfg_row = QHBoxLayout()
        cfg_row.setSpacing(8)
        self.kilo_target_combo = QComboBox()
        self.kilo_target_combo.addItem("Global Kilo config", "global")
        self.kilo_target_combo.addItem("Project Kilo config", "project")
        cfg_row.addWidget(QLabel("Kilo config target"))
        cfg_row.addWidget(self.kilo_target_combo)
        cfg_row.addStretch()
        models_layout.addLayout(cfg_row)
        layout.addWidget(models_group)

        pull_group = QGroupBox("Download model (explicit)")
        pull_layout = QVBoxLayout(pull_group)
        pull_layout.setSpacing(8)
        pull_note = QLabel("Model name (e.g. qwen2.5-coder:7b). Large models require confirmation.")
        pull_note.setObjectName("mutedLabel")
        pull_layout.addWidget(pull_note)
        self.pull_name = QLineEdit()
        self.pull_name.setPlaceholderText("model:tag")
        pull_layout.addWidget(self.pull_name)
        prow = QHBoxLayout()
        prow.setSpacing(6)
        self.pull_btn = QPushButton("Download")
        self.pull_btn.setObjectName("compactButton")
        self.pull_btn.setProperty("primary", True)
        self.pull_btn.clicked.connect(self.pull_model)
        self.cancel_pull_btn = QPushButton("Cancel download")
        self.cancel_pull_btn.setObjectName("compactButton")
        self.cancel_pull_btn.setProperty("danger", True)
        self.cancel_pull_btn.clicked.connect(self.cancel_pull)
        self.cancel_pull_btn.setEnabled(False)
        prow.addWidget(self.pull_btn)
        prow.addWidget(self.cancel_pull_btn)
        prow.addStretch()
        pull_layout.addLayout(prow)
        self.pull_progress = QProgressBar()
        self.pull_progress.setRange(0, 100)
        self.pull_progress.setValue(0)
        pull_layout.addWidget(self.pull_progress)
        self.pull_status = QLabel("No download running.")
        self.pull_status.setObjectName("mutedLabel")
        self.pull_status.setWordWrap(True)
        pull_layout.addWidget(self.pull_status)
        layout.addWidget(pull_group)

        rec_group = QGroupBox("Hardware fit recommendations")
        rec_layout = QVBoxLayout(rec_group)
        self.rec_list = QListWidget()
        self.rec_list.setMinimumHeight(110)
        self.rec_list.itemClicked.connect(self._recommendation_clicked)
        rec_layout.addWidget(self.rec_list)
        layout.addWidget(rec_group)

        kilo_ext_group = QGroupBox("Kilo Rules & MCP Servers")
        kilo_ext_layout = QVBoxLayout(kilo_ext_group)
        kilo_ext_layout.setSpacing(8)
        self.kilo_rules_label = QLabel("Kilo rules: not checked")
        self.kilo_rules_label.setObjectName("mutedLabel")
        self.kilo_rules_label.setWordWrap(True)
        kilo_ext_layout.addWidget(self.kilo_rules_label)
        self.rules_list = QListWidget()
        self.rules_list.setMinimumHeight(80)
        self.rules_list.setMaximumHeight(120)
        self.rules_list.itemDoubleClicked.connect(lambda _item: self.edit_selected_rule())
        kilo_ext_layout.addWidget(self.rules_list)
        rules_row = QHBoxLayout()
        rules_row.setSpacing(6)
        self.edit_rule_btn = QPushButton("View / Edit Rule")
        self.edit_rule_btn.setObjectName("compactButton")
        self.edit_rule_btn.setProperty("secondary", True)
        self.edit_rule_btn.clicked.connect(self.edit_selected_rule)
        self.new_rule_btn = QPushButton("New Rule File")
        self.new_rule_btn.setObjectName("compactButton")
        self.new_rule_btn.setProperty("secondary", True)
        self.new_rule_btn.clicked.connect(self.create_rule_file)
        rules_row.addWidget(self.edit_rule_btn)
        rules_row.addWidget(self.new_rule_btn)
        rules_row.addStretch()
        kilo_ext_layout.addLayout(rules_row)

        self.mcp_list = QListWidget()
        self.mcp_list.setMinimumHeight(90)
        self.mcp_list.setMaximumHeight(140)
        kilo_ext_layout.addWidget(self.mcp_list)
        mcp_row = QHBoxLayout()
        mcp_row.setSpacing(6)
        self.add_mcp_btn = QPushButton("Add MCP Server")
        self.add_mcp_btn.setObjectName("compactButton")
        self.add_mcp_btn.setProperty("secondary", True)
        self.add_mcp_btn.clicked.connect(self.add_mcp_server)
        self.remove_mcp_btn = QPushButton("Remove MCP Server")
        self.remove_mcp_btn.setObjectName("compactButton")
        self.remove_mcp_btn.setProperty("danger", True)
        self.remove_mcp_btn.clicked.connect(self.remove_mcp_server)
        mcp_row.addWidget(self.add_mcp_btn)
        mcp_row.addWidget(self.remove_mcp_btn)
        mcp_row.addStretch()
        kilo_ext_layout.addLayout(mcp_row)

        self.skills_list = QListWidget()
        self.skills_list.setMinimumHeight(64)
        self.skills_list.setMaximumHeight(104)
        kilo_ext_layout.addWidget(self.skills_list)
        layout.addWidget(kilo_ext_group)

        self.log = QPlainTextEdit()
        self.log.setObjectName("outputLog")
        self.log.setReadOnly(True)
        self.log.setMinimumHeight(120)
        self.log.setMaximumBlockCount(2000)
        font = QFont("JetBrains Mono", 9)
        font.setStyleHint(QFont.StyleHint.Monospace)
        self.log.setFont(font)
        self.log.setPlaceholderText("Runtime/model activity...")
        layout.addWidget(self.log)

        scroll.setWidget(body)
        outer_layout.addWidget(scroll, 1)

    def log_line(self, text: str) -> None:
        self.log.appendPlainText(text)
        self.status_changed.emit(text)

    def refresh(self) -> None:
        """Refresh runtime, model, hardware and Kilo state without blocking the UI."""
        if self._refreshing:
            return
        self._refreshing = True
        self.refresh_btn.setEnabled(False)
        self.refresh_btn.setText("Checking…")
        self.status_label.setText("Checking local runtime…")
        worker = threading.Thread(target=self._refresh_worker, daemon=True)
        worker.start()

    def _refresh_worker(self) -> None:
        payload: dict[str, Any] = {}
        error = ""
        try:
            st = self._mgr.status()
            payload["status"] = st
            payload["models"] = list(st.models or [])
            payload["running"] = list(st.running_models or [])
            try:
                payload["compat"] = build_compatibility_report(self._mgr.base_url)
            except Exception as exc:
                payload["compat_error"] = str(exc)
            try:
                global_mgr = KiloConfigManager(default_global_config_path())
                payload["kilo_global"] = global_mgr.inspect_local_ollama()
                global_mcp = global_mgr.list_mcp_servers()
                project_mcp: dict[str, Any] = {}
                if self._workspace_root:
                    proj_mgr = KiloConfigManager(default_project_config_path(Path(self._workspace_root)))
                    payload["kilo_project"] = proj_mgr.inspect_local_ollama()
                    project_mcp = proj_mgr.list_mcp_servers()
                payload["kilo_mcp"] = {"global": global_mcp, "project": project_mcp}
            except Exception as exc:
                payload["kilo_error"] = str(exc)
            try:
                root_path = Path(self._workspace_root) if self._workspace_root else None
                payload["kilo_rules"] = discover_rules(root_path)
                payload["kilo_skills"] = discover_skills(root_path)
            except Exception:
                payload["kilo_rules"] = []
                payload["kilo_skills"] = []
            try:
                payload["hardware"] = detect_hardware()
            except Exception as exc:
                payload["hardware_error"] = str(exc)
        except Exception as exc:
            error = str(exc)
        self._refresh_done.emit(payload, error)

    @Slot(object, str)
    def _on_refresh_done(self, payload: dict, error: str) -> None:
        self._refreshing = False
        self.refresh_btn.setEnabled(True)
        self.refresh_btn.setText("Refresh")
        if error:
            self.status_label.setText(f"Status check failed: {error}. Start Ollama, then press Refresh.")
            return
        st = payload.get("status")
        if st is None:
            self.status_label.setText("No status available. Press Refresh to try again.")
            return
        self._render_status(st, payload)
        self._populate_models(st)
        self._render_hardware(payload)
        model_names = [
            str(m.get("name") or m.get("model") or "")
            for m in (st.models or [])
            if isinstance(m, dict) and (m.get("name") or m.get("model"))
        ]
        self.models_discovered.emit(model_names)

    def _render_status(self, st: Any, payload: dict | None = None) -> None:
        payload = payload or {}
        recovery = self._mgr.recover_managed_state()
        parts = [
            f"Installed: {'yes' if st.installed else 'no'}",
            f"Executable: {st.executable or 'not found'}",
            f"Version: {st.version or 'unknown'}",
            f"API: {'reachable' if st.api_reachable else 'not reachable'} ({st.base_url})",
            f"Managed by Kali: {'yes' if st.managed_by_kali else 'no'}",
            f"Managed PID: {st.managed_pid or 'none'}",
            f"Running models: {len(st.running_models)}",
        ]
        if recovery.get("cleared"):
            parts.append("Recovered stale Kali-managed state.")
        if st.error:
            parts.append(f"Error: {st.error}")
        self.status_label.setText(" | ".join(parts))
        running = st.running_models or []
        self.running_label.setText(f"Loaded models: {OllamaRuntimeManager.format_running_models(running)}")
        report = payload.get("compat")
        if report is not None:
            self.kilo_label.setText(
                f"Kilo CLI: {'yes' if report.kilo_installed else 'no'} | "
                f"Version: {report.kilo_version or 'unknown'} | "
                f"ACP: {'yes' if report.kilo_acp_supported else 'no'}"
            )
            msg = f"Compatibility: {report.recommended_action}"
            if report.warnings:
                msg += " | Warnings: " + " ; ".join(report.warnings[:2])
            self.compat_label.setText(msg)
        elif payload.get("compat_error"):
            self.kilo_label.setText(f"Kilo CLI: check failed ({payload['compat_error']})")
            self.compat_label.setText(f"Compatibility check failed: {payload['compat_error']}")
        else:
            self.kilo_label.setText("Kilo CLI: not checked")
            self.compat_label.setText("Compatibility: not checked")
        if payload.get("kilo_error"):
            self.kilo_config_label.setText(f"Kilo config check failed: {payload['kilo_error']}")
        elif "kilo_global" in payload:
            global_cfg = payload.get("kilo_global") or {}
            parts = []
            parts.append(
                f"Global: {global_cfg.get('model') or 'none'} @ {global_cfg.get('base_url') or 'none'}"
            )
            if global_cfg.get("error"):
                parts.append(f"global error={global_cfg.get('error')}")
            proj = payload.get("kilo_project")
            if isinstance(proj, dict):
                proj_file = Path(str(proj.get("path"))).name
                parts.append(
                    f"Project: {proj.get('model') or 'none'} @ {proj.get('base_url') or 'none'} ({proj_file})"
                )
                if proj.get("error"):
                    parts.append(f"project error={proj.get('error')}")
            self.kilo_config_label.setText("Kilo config: " + " | ".join(parts))
        else:
            self.kilo_config_label.setText("Kilo config: not checked")
        self._render_kilo_extensions(payload)

    def _populate_models(self, st: Any) -> None:
        self.models_list.clear()
        running = {m.get("name") for m in (st.running_models or []) if isinstance(m, dict)}
        for m in st.models or []:
            if not isinstance(m, dict):
                continue
            name = str(m.get("name") or m.get("model") or "")
            size = m.get("size")
            details = m.get("details") or {}
            q = details.get("quantization_level") if isinstance(details, dict) else None
            cap = self._caps.get(name, "ollama")
            label = name
            if isinstance(size, int) and size > 0:
                label += f"  ({size / (1024**3):.1f} GB)"
            if q:
                label += f"  [{q}]"
            if name in running:
                label += "  [loaded/running]"
            if cap.smoke_ok is True:
                label += "  [smoke:ok]"
            elif cap.smoke_ok is False:
                label += "  [smoke:fail]"
            if cap.tool_call_ok is True:
                label += "  [tools:validated]"
            elif cap.tool_call_ok is False:
                label += "  [tools:fail]"
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, m)
            self.models_list.addItem(item)
        if self.models_list.count() == 0:
            self.models_list.addItem("No local Ollama models installed.")

    def _render_hardware(self, payload: dict) -> None:
        if payload.get("hardware_error"):
            self.hardware_label.setText(f"Hardware check failed: {payload['hardware_error']}")
            return
        hw = payload.get("hardware")
        if hw is None:
            self.hardware_label.setText("Hardware not detected")
            return
        ram = f"{hw.ram_total_bytes / (1024**3):.1f} GB" if hw.ram_total_bytes else "unknown"
        disk = f"{hw.disk_free_bytes / (1024**3):.1f} GB free" if hw.disk_free_bytes else "unknown"
        vram = f"{hw.gpu_vram_bytes / (1024**3):.1f} GB VRAM" if hw.gpu_vram_bytes else "VRAM unknown"
        self.hardware_label.setText(
            f"RAM {ram} | Disk {disk} | GPU {hw.gpu_name or 'unknown'} ({vram}) | Accel {hw.acceleration}"
        )
        self.rec_list.clear()
        for rec in recommend_profiles(hw):
            size_txt = f" · {rec['disk_gb']} GB" if rec.get("disk_gb") else ""
            label = f"[{rec['fit_status']}] {rec['label']}{size_txt}"
            if rec.get("fit_reasons"):
                label += " — " + "; ".join(rec["fit_reasons"][:2])
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, rec)
            self.rec_list.addItem(item)
        if not self.rec_list.count():
            self.rec_list.addItem("No hardware profiles available.")

    def _selected_model_name(self) -> str:
        item = self.models_list.currentItem()
        if item is None:
            return ""
        data = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(data, dict):
            return str(data.get("name") or data.get("model") or "")
        return ""

    def _emit_selected(self) -> None:
        name = self._selected_model_name()
        if name:
            self.log_line(f"Selected model: {name}")
            self.model_selected.emit(name)
            self.status_changed.emit(f"model:{name}")

    def _use_free_kilo(self) -> None:
        free_model = "kilo/kilo-auto/free"
        self.log_line(f"Quick-selected Free Kilo model: {free_model}")
        self.model_selected.emit(free_model)
        self.status_changed.emit(f"model:{free_model}")

    def _select_best_local(self) -> None:
        installed: list[str] = []
        for idx in range(self.models_list.count()):
            it = self.models_list.item(idx)
            data = it.data(Qt.ItemDataRole.UserRole) if it is not None else None
            if isinstance(data, dict):
                m_name = str(data.get("name") or data.get("model") or "")
                if m_name:
                    installed.append(m_name)
        if not installed:
            QMessageBox.information(
                self,
                "Best local model",
                "No local Ollama models are installed yet. Select a compatible profile below and click Download.",
            )
            return
        try:
            hw = detect_hardware()
            compatible_ids = [
                r["id"]
                for r in recommend_profiles(hw)
                if r.get("fit_status") == "compatible"
            ]
        except Exception:
            compatible_ids = []
        chosen = next((cid for cid in compatible_ids if cid in installed), installed[0])
        for idx in range(self.models_list.count()):
            it = self.models_list.item(idx)
            data = it.data(Qt.ItemDataRole.UserRole) if it is not None else None
            if isinstance(data, dict) and str(data.get("name") or data.get("model") or "") == chosen:
                self.models_list.setCurrentItem(it)
                break
        self.log_line(f"Quick-selected best local Ollama model: {chosen}")
        self.model_selected.emit(chosen)
        self.status_changed.emit(f"model:{chosen}")

    def apply_role(self, role: str) -> None:
        name = self._selected_model_name() or self.pull_name.text().strip()
        if not name:
            QMessageBox.warning(self, "Model role", "Select or enter a local model name first.")
            return
        self.status_changed.emit(f"role:{role}:{name}")

    def _assign_role_clicked(self) -> None:
        role = str(self.role_combo.currentData() or "")
        if role:
            self.apply_role(role)

    def _recommendation_clicked(self, item: QListWidgetItem) -> None:
        rec = item.data(Qt.ItemDataRole.UserRole) or {}
        model_id = str(rec.get("id") or "")
        if model_id:
            self.pull_name.setText(model_id)
            self.log_line(f"Recommendation selected: {model_id} ({rec.get('fit_status')})")

    def show_install_guidance(self) -> None:
        QMessageBox.information(
            self,
            "Install Ollama",
            "Ollama is not installed or not detected.\n\n"
            "1. Download Ollama from https://ollama.com/download\n"
            "2. Install it and allow it to run locally.\n"
            "3. Return to Kali and click Refresh.\n\n"
            "Kali does not download or install Ollama automatically.",
        )

    def adopt_external_service(self) -> None:
        st = self._mgr.status()
        if not st.api_reachable:
            QMessageBox.information(self, "Ollama", "No reachable local Ollama API was found. Start Ollama first.")
            return
        if st.managed_by_kali:
            QMessageBox.information(self, "Ollama", "This Ollama process is already Kali-managed.")
            return
        answer = QMessageBox.question(
            self,
            "Adopt as observed",
            "A local Ollama service is reachable but was not started by Kali.\n\n"
            "Kali can record it as an observed external service for status continuity, but will NOT claim ownership "
            "or stop it automatically.\n\nContinue?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        rec = self._mgr.adopt_running_service()
        self.log_line(f"Recorded external Ollama service as observed (not owned): {rec}")
        self.refresh()

    def clear_stale_state(self) -> None:
        rec = self._mgr.recover_managed_state()
        if rec.get("cleared"):
            self.log_line("Cleared stale Kali-managed Ollama state.")
        else:
            self.log_line(f"No stale Kali-managed state cleared: {rec}")
        self.refresh()

    def start_ollama(self) -> None:
        st = self._mgr.status()
        if not st.installed:
            self.show_install_guidance()
            return
        if st.api_reachable:
            self.log_line("Ollama API is already reachable.")
            self.refresh()
            return
        answer = QMessageBox.question(
            self,
            "Start Ollama",
            "Start local Ollama service (ollama serve) on 127.0.0.1:11434 as a Kali-managed process?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self.log_line("Starting Ollama...")
        st = self._mgr.start()
        if st.error:
            QMessageBox.warning(self, "Ollama", st.error)
            self.log_line(f"Start failed: {st.error}")
        else:
            self.log_line("Ollama started/reachable.")
        self.refresh()

    def stop_ollama(self) -> None:
        st = self._mgr.status()
        if not st.managed_by_kali:
            QMessageBox.information(
                self,
                "Ollama",
                "No Kali-managed Ollama process is running. "
                "Kali will not stop external Ollama processes.",
            )
            return
        answer = QMessageBox.question(
            self,
            "Stop Ollama",
            f"Stop Kali-managed Ollama process (PID {st.managed_pid})?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        st = self._mgr.stop(force=True)
        if st.error:
            QMessageBox.warning(self, "Ollama", st.error)
        self.log_line("Stop requested.")
        self.refresh()

    def delete_selected(self) -> None:
        name = self._selected_model_name()
        if not name:
            return
        answer = QMessageBox.warning(
            self,
            "Delete model",
            f"Delete local Ollama model '{name}'?\n\nThis removes the local model files managed by Ollama.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        res = self._mgr.delete_model(name)
        if res.get("error"):
            QMessageBox.warning(self, "Delete failed", str(res.get("error")))
        self.log_line(f"Delete {name}: {res}")
        self.refresh()

    def inspect_selected(self) -> None:
        name = self._selected_model_name()
        if not name:
            return
        try:
            data = self._mgr.show_model(name)
            details = data.get("details") or {}
            cap = self._caps.get(name, "ollama")
            if cap.tool_call_ok is True:
                tool_call_status = "pass (single test)"
            elif cap.tool_call_ok is False:
                tool_call_status = "fail"
            else:
                tool_call_status = "not tested"
            msg = [
                f"Name: {name}",
                f"Family: {details.get('family', 'unknown')}",
                f"Parameter size: {details.get('parameter_size', 'unknown')}",
                f"Quantization: {details.get('quantization_level', 'unknown')}",
                f"Format: {details.get('format', 'unknown')}",
                f"Context (reported): {details.get('context_length', 'unknown')}",
                "",
                f"Smoke test: {'pass' if cap.smoke_ok is True else 'fail' if cap.smoke_ok is False else 'not tested'}",
                f"Tool-call validation: {tool_call_status}",
                f"Last tested: {cap.last_tested_at or 'never'}",
            ]
            if cap.smoke_detail:
                msg.append(f"Smoke detail: {cap.smoke_detail[:200]}")
            if cap.tool_call_detail:
                msg.append(f"Tool detail: {cap.tool_call_detail[:200]}")
            parameters = str(data.get("parameters") or "").strip()
            template = str(data.get("template") or "").strip()
            modelfile = str(data.get("modelfile") or "").strip()
            if parameters:
                msg.extend(["", "--- Parameters ---", parameters[:1200]])
            if template:
                msg.extend(["", "--- Template ---", template[:1200]])
            if modelfile:
                msg.extend(["", "--- Modelfile ---", modelfile[:1600]])

            dlg = QDialog(self)
            dlg.setWindowTitle(f"Model details — {name}")
            dlg.resize(560, 460)
            vlay = QVBoxLayout(dlg)
            text_box = QPlainTextEdit()
            text_box.setReadOnly(True)
            text_box.setPlainText("\n".join(msg))
            vlay.addWidget(text_box, 1)
            btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok)
            btns.accepted.connect(dlg.accept)
            vlay.addWidget(btns)
            dlg.exec()
        except Exception as exc:
            QMessageBox.warning(self, "Inspect failed", str(exc))

    def smoke_test_selected(self) -> None:
        name = self._selected_model_name()
        if not name:
            return
        answer = QMessageBox.question(
            self,
            "Smoke test model",
            f"Run a minimal local smoke test for '{name}'?\n\n"
            "This will send a tiny prompt to Ollama and may load the model into memory (RAM/VRAM/CPU use). "
            "It does NOT validate full coding-agent tool use.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self.log_line(f"Smoke test started: {name}")
        self.smoke_btn.setEnabled(False)

        def worker() -> None:
            err = ""
            res: dict[str, Any] = {}
            try:
                res = self._mgr.smoke_test(name)
            except Exception as exc:
                err = str(exc)

            def done() -> None:
                self.smoke_btn.setEnabled(True)
                if err:
                    self._caps.update(name, "ollama", smoke_ok=False, smoke_detail=err, last_tested_at=_now_iso())
                    self.log_line(f"Smoke test failed: {err}")
                    QMessageBox.warning(self, "Smoke test failed", err)
                    self.refresh()
                    return
                if res.get("error"):
                    detail = str(res.get("error"))
                    self._caps.update(name, "ollama", smoke_ok=False, smoke_detail=detail, last_tested_at=_now_iso())
                    self.log_line(f"Smoke test error: {detail}")
                    QMessageBox.warning(self, "Smoke test failed", detail)
                    self.refresh()
                    return
                text = str(res.get("response") or "").strip()
                self._caps.update(name, "ollama", smoke_ok=True, smoke_detail=text[:200], last_tested_at=_now_iso())
                self.log_line(f"Smoke test response: {text[:200]}")
                QMessageBox.information(
                    self,
                    "Smoke test",
                    f"Model responded.\n\nResponse: {text[:200] or '(empty)'}\n\n"
                    "Result: chat smoke test only. Tool-calling/agent validation still required.",
                )
                self.refresh()

            try:
                from aura.ui.qt import QTimer
                QTimer.singleShot(0, done)
            except Exception:
                done()

        threading.Thread(target=worker, daemon=True, name="ollama-smoke-test").start()

    def validate_tool_calls_selected(self) -> None:
        name = self._selected_model_name()
        if not name:
            return
        answer = QMessageBox.warning(
            self,
            "Validate tool calling",
            f"Run a local tool-calling validation for '{name}'?\n\n"
            "This sends a test prompt that asks the model to emit a tool call. It may load the model into memory "
            "and can be slow on CPU. A pass means the model emitted one valid tool call in this test; it does NOT "
            "guarantee reliable multi-step coding-agent behavior.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return

        self.log_line(f"Tool-call validation started: {name}")
        self.validate_btn.setEnabled(False)

        def worker() -> None:
            err = ""
            result = None
            try:
                cfg = AppConfig()
                cfg.ai.provider = "ollama"
                cfg.ai.base_url = self._mgr.base_url
                cfg.ai.model_name = name
                cfg.ai.model_path = name
                mm = ModelManager(cfg)
                result = validate_tool_call_sync(mm, model=name)
            except Exception as exc:
                err = str(exc)

            def done() -> None:
                self.validate_btn.setEnabled(True)
                if err:
                    self._caps.update(
                        name,
                        "ollama",
                        tool_call_ok=False,
                        tool_call_detail=err,
                        last_tested_at=_now_iso(),
                    )
                    self.log_line(f"Tool-call validation failed: {err}")
                    QMessageBox.warning(self, "Tool-call validation failed", err)
                    self.refresh()
                    return
                if result is None:
                    QMessageBox.warning(self, "Tool-call validation failed", "No result.")
                    return
                if result.ok:
                    self._caps.update(
                        name,
                        "ollama",
                        tool_call_ok=True,
                        tool_call_detail=f"ok:{result.tool_name}",
                        last_tested_at=_now_iso(),
                    )
                    self.log_line(f"Tool-call validation passed: {name} ({result.tool_name})")
                    QMessageBox.information(
                        self,
                        "Tool-call validation",
                        f"PASS (single-tool test)\n\nModel: {name}\nTool: {result.tool_name}\n\n"
                        "This confirms one valid tool call. Run broader agent tasks before marking as agent-validated.",
                    )
                else:
                    self._caps.update(
                        name,
                        "ollama",
                        tool_call_ok=False,
                        tool_call_detail=result.error[:300],
                        last_tested_at=_now_iso(),
                    )
                    self.log_line(f"Tool-call validation failed: {name}: {result.error}")
                    QMessageBox.warning(
                        self,
                        "Tool-call validation",
                        f"FAIL\n\nModel: {name}\nReason: {result.error}\n\n"
                        "Do not mark this model as coding-agent compatible based on this result.",
                    )
                self.refresh()

            try:
                from aura.ui.qt import QTimer
                QTimer.singleShot(0, done)
            except Exception:
                done()

        threading.Thread(target=worker, daemon=True, name="ollama-tool-validate").start()

    def load_selected(self) -> None:
        name = self._selected_model_name()
        if not name:
            return
        # Hardware/size warning before loading.
        try:
            hw = detect_hardware()
            recs = {r["id"]: r for r in recommend_profiles(hw)}
            rec = recs.get(name)
            warning = ""
            if rec and rec.get("fit_status") == "too_heavy":
                warning = "\n\nHardware warning:\n" + "\n".join(rec.get("fit_reasons") or [])
            elif any(x in name.lower() for x in ["30b", "24b", "70b", "32b"]):
                warning = "\n\nThis model name looks large for this machine. Loading may exhaust memory."
            answer = QMessageBox.warning(
                self,
                "Load model",
                f"Ask Ollama to load '{name}' into memory now?\n\n"
                "This may use significant RAM/VRAM and may be slow on CPU."
                f"{warning}\n\nContinue?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
        except Exception:
            answer = QMessageBox.question(
                self,
                "Load model",
                f"Ask Ollama to load '{name}' into memory now?\n\n"
                "This may use significant RAM/VRAM and may be slow on CPU.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
        if answer != QMessageBox.StandardButton.Yes:
            return
        keep_alive = str(self.keep_alive_combo.currentData() or "10m") if hasattr(self, "keep_alive_combo") else "10m"
        try:
            res = self._mgr.load_model(name, keep_alive=keep_alive)
            self.log_line(f"Load {name} (keep_alive={keep_alive}): {res}")
            self.refresh()
        except Exception as exc:
            QMessageBox.warning(self, "Load failed", str(exc))

    def unload_selected(self) -> None:
        name = self._selected_model_name()
        if not name:
            return
        answer = QMessageBox.question(
            self,
            "Unload model",
            f"Ask Ollama to unload '{name}' from memory now?\n\nThis does not delete the model.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            res = self._mgr.unload_model(name)
            self.log_line(f"Unload {name}: {res}")
            self.refresh()
        except Exception as exc:
            QMessageBox.warning(self, "Unload failed", str(exc))

    def apply_to_kilo(self) -> None:
        name = self._selected_model_name() or self.pull_name.text().strip()
        if not name:
            QMessageBox.warning(self, "Kilo config", "Select or enter a local model name first.")
            return
        # Capability warning before making Kilo use the model.
        cap = self._caps.get(name, "ollama")
        if cap.tool_call_ok is False:
            ans = QMessageBox.warning(
                self,
                "Model tool-calling not validated",
                f"'{name}' failed the last local tool-calling validation.\n\n"
                f"{cap.tool_call_detail or ''}\n\n"
                "Apply to Kilo config anyway?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if ans != QMessageBox.StandardButton.Yes:
                return
        elif cap.tool_call_ok is None:
            ans = QMessageBox.information(
                self,
                "Model not tool-validated",
                f"'{name}' has not passed a local tool-calling validation test.\n\nApply to Kilo config anyway?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes,
            )
            if ans != QMessageBox.StandardButton.Yes:
                return
        target_kind = str(self.kilo_target_combo.currentData() or "global")
        if target_kind == "project":
            if not self._workspace_root:
                QMessageBox.warning(self, "Kilo config", "Open a project first to write a project Kilo config.")
                return
            cfg_path = default_project_config_path(Path(self._workspace_root))
        else:
            cfg_path = default_global_config_path()
        sidecar = False
        if cfg_path.exists() and cfg_path.suffix.lower() == ".jsonc":
            answer = QMessageBox.warning(
                self,
                "Kilo config (JSONC)",
                f"Existing JSONC config found at {cfg_path}.\n\n"
                "Kali will NOT overwrite JSONC. It can write a JSON sidecar (kilo.json) next to it "
                "and leave JSONC untouched. "
                "You must verify Kilo config precedence.\n\nContinue?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
            sidecar = True
        target = cfg_path.with_suffix('.json') if sidecar else cfg_path
        answer = QMessageBox.question(
            self,
            "Apply to Kilo config",
            f"Write local Ollama provider settings to:\n{target}\n\n"
            f"model = ollama/{name}\nbaseURL = http://127.0.0.1:11434/v1\n\n"
            "A backup will be created if the target file exists. Other config keys are preserved.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            mgr = KiloConfigManager(cfg_path)
            change = mgr.ensure_local_ollama(
                model=name,
                base_url="http://127.0.0.1:11434/v1",
                context=32768,
                output=8192,
                tool_call=True,
                allow_sidecar_for_jsonc=sidecar,
            )
            msg = f"Updated {change.path}" if change.changed else f"No changes needed for {change.path}"
            if change.backup_path:
                msg += f"\nBackup: {change.backup_path}"
            if change.warnings:
                msg += "\n" + "\n".join(change.warnings)
            self.log_line(msg)
            QMessageBox.information(self, "Kilo config", msg)
        except Exception as exc:
            QMessageBox.critical(self, "Kilo config failed", str(exc))

    def pull_model(self) -> None:
        name = self.pull_name.text().strip()
        if not name:
            return
        if self._pulling:
            return
        # Fit warning
        try:
            hw = detect_hardware()
            recs = {r["id"]: r for r in recommend_profiles(hw)}
            rec = recs.get(name)
            if rec and rec.get("fit_status") == "too_heavy":
                answer = QMessageBox.warning(
                    self,
                    "Large model warning",
                    (
                        f"{name} may be too heavy for this machine.\n\n"
                        + "\n".join(rec.get("fit_reasons") or [])
                        + "\n\nDownload anyway?"
                    ),
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No,
                )
                if answer != QMessageBox.StandardButton.Yes:
                    return
            elif rec is None and any(x in name.lower() for x in ["30b", "24b", "70b", "32b"]):
                answer = QMessageBox.warning(
                    self,
                    "Large model warning",
                    f"{name} looks large. Download only if you are sure this machine can run it.\n\nContinue?",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No,
                )
                if answer != QMessageBox.StandardButton.Yes:
                    return
        except Exception:
            pass

        answer = QMessageBox.question(
            self,
            "Download model",
            f"Download Ollama model '{name}' now?\n\nThis can use significant disk space and network bandwidth.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return

        self._pull_cancel.clear()
        self._pulling = True
        self.pull_btn.setEnabled(False)
        self.cancel_pull_btn.setEnabled(True)
        self.pull_progress.setValue(0)
        self.pull_status.setText(f"Downloading {name}...")
        self.log_line(f"Pull started: {name}")

        def worker() -> None:
            err = ""
            try:
                def on_progress(evt: dict[str, Any]) -> None:
                    status = str(evt.get("status") or "")
                    total = evt.get("total")
                    completed = evt.get("completed")
                    pct = -1
                    text = status or "Downloading..."
                    if isinstance(total, int) and isinstance(completed, int) and total > 0:
                        pct = int(completed * 100 / total)
                        text = f"{status} {pct}% ({completed/(1024**3):.2f}/{total/(1024**3):.2f} GB)"
                    self._pull_progress.emit(pct, text)

                self._mgr.pull_model(name, on_progress=on_progress, should_cancel=self._pull_cancel.is_set)
            except Exception as exc:
                err = str(exc)
            self._pull_done.emit(name, err, self._pull_cancel.is_set())

        threading.Thread(target=worker, daemon=True, name="ollama-pull").start()

    def selected_model(self) -> str:
        return self._selected_model_name()

    def set_workspace_root(self, path: str) -> None:
        self._workspace_root = str(path or "")

    def set_base_url(self, base_url: str) -> None:
        normalized = self._mgr.set_base_url(base_url)
        if hasattr(self, "base_url_edit") and self.base_url_edit.text().strip() != normalized:
            self.base_url_edit.setText(normalized)

    def apply_base_url(self) -> None:
        raw = self.base_url_edit.text().strip() if hasattr(self, "base_url_edit") else ""
        normalized = self._mgr.set_base_url(raw)
        if hasattr(self, "base_url_edit"):
            self.base_url_edit.setText(normalized)
        self.log_line(f"Ollama URL set to: {normalized}")
        self.base_url_changed.emit(normalized)
        self.refresh()

    def cancel_pull(self) -> None:
        if self._pulling:
            self._pull_cancel.set()
            self.pull_status.setText("Cancelling download...")
            self.log_line("Pull cancellation requested.")

    def _on_pull_progress(self, pct: int, text: str) -> None:
        if pct >= 0:
            self.pull_progress.setValue(max(0, min(100, pct)))
        self.pull_status.setText(text)

    def _on_pull_done(self, name: str, error: str, cancelled: bool) -> None:
        self._pulling = False
        self.pull_btn.setEnabled(True)
        self.cancel_pull_btn.setEnabled(False)
        if cancelled:
            self.pull_status.setText(f"Download cancelled: {name}")
            self.log_line(f"Pull cancelled: {name}")
        elif error:
            self.pull_status.setText(f"Download failed: {error}")
            self.log_line(f"Pull failed: {error}")
            QMessageBox.warning(self, "Download failed", error)
        else:
            self.pull_progress.setValue(100)
            self.pull_status.setText(f"Download complete: {name}")
            self.log_line(f"Pull complete: {name}")
        self.refresh()

    def copy_selected(self) -> None:
        source = self._selected_model_name()
        if not source:
            QMessageBox.warning(self, "Copy model", "Select an installed Ollama model first.")
            return
        dest, ok = QInputDialog.getText(
            self,
            "Copy / Alias Model",
            f"Create local alias or copy from '{source}':",
            text=f"{source.split(':')[0]}:custom",
        )
        dest = dest.strip()
        if not ok or not dest:
            return
        self.copy_btn.setEnabled(False)
        self.log_line(f"Copying {source} -> {dest}...")

        def worker() -> None:
            err = ""
            res: dict[str, Any] = {}
            try:
                res = self._mgr.copy_model(source, dest)
            except Exception as exc:
                err = str(exc)

            def done() -> None:
                self.copy_btn.setEnabled(True)
                if err or res.get("error"):
                    detail = err or str(res.get("error"))
                    self.log_line(f"Copy failed: {detail}")
                    QMessageBox.warning(self, "Copy failed", detail)
                else:
                    self.log_line(f"Copied model: {source} -> {dest}")
                self.refresh()

            try:
                QTimer.singleShot(0, done)
            except Exception:
                done()

        threading.Thread(target=worker, daemon=True, name="ollama-copy").start()

    def create_custom_model(self) -> None:
        dlg = QDialog(self)
        dlg.setWindowTitle("Create Custom Ollama Model")
        dlg.setMinimumWidth(460)
        form = QFormLayout(dlg)
        name_input = QLineEdit()
        name_input.setPlaceholderText("e.g. kali-coder:7b")
        base_input = QLineEdit(self._selected_model_name() or "qwen2.5-coder:7b")
        system_input = QPlainTextEdit()
        system_input.setPlaceholderText("Optional custom system prompt...")
        system_input.setMaximumHeight(110)
        temp_input = QDoubleSpinBox()
        temp_input.setRange(0.0, 2.0)
        temp_input.setSingleStep(0.1)
        temp_input.setValue(0.2)
        ctx_input = QSpinBox()
        ctx_input.setRange(2048, 262144)
        ctx_input.setSingleStep(1024)
        ctx_input.setValue(32768)
        form.addRow("New model tag", name_input)
        form.addRow("Base model (FROM)", base_input)
        form.addRow("System prompt", system_input)
        form.addRow("Temperature", temp_input)
        form.addRow("Context (num_ctx)", ctx_input)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dlg.accept)
        buttons.rejected.connect(dlg.reject)
        form.addRow(buttons)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        new_name = name_input.text().strip()
        from_model = base_input.text().strip()
        if not new_name or not from_model:
            QMessageBox.warning(self, "Create model", "Both a new model tag and base model are required.")
            return
        system_prompt = system_input.toPlainText().strip()
        params = {"temperature": float(temp_input.value()), "num_ctx": int(ctx_input.value())}
        self.create_model_btn.setEnabled(False)
        self.log_line(f"Creating custom model {new_name} from {from_model}...")

        def worker() -> None:
            err = ""
            res: dict[str, Any] = {}
            try:
                res = self._mgr.create_model(
                    new_name,
                    from_model=from_model,
                    system=system_prompt,
                    parameters=params,
                )
            except Exception as exc:
                err = str(exc)

            def done() -> None:
                self.create_model_btn.setEnabled(True)
                if err or res.get("error"):
                    detail = err or str(res.get("error"))
                    self.log_line(f"Create model failed: {detail}")
                    QMessageBox.warning(self, "Create model failed", detail)
                else:
                    self.log_line(f"Created model '{new_name}' from '{from_model}'.")
                self.refresh()

            try:
                QTimer.singleShot(0, done)
            except Exception:
                done()

        threading.Thread(target=worker, daemon=True, name="ollama-create").start()

    def embed_test_selected(self) -> None:
        name = self._selected_model_name()
        if not name:
            QMessageBox.warning(self, "Embed test", "Select a local model first.")
            return
        self.embed_btn.setEnabled(False)
        self.log_line(f"Embedding test started: {name}")

        def worker() -> None:
            err = ""
            res: dict[str, Any] = {}
            t0 = time.monotonic()
            try:
                res = self._mgr.embed(name, "def hello(): return 'kali'")
            except Exception as exc:
                err = str(exc)
            elapsed_ms = int((time.monotonic() - t0) * 1000)

            def done() -> None:
                self.embed_btn.setEnabled(True)
                if err or res.get("error"):
                    detail = err or str(res.get("error"))
                    self.log_line(f"Embed test failed ({name}): {detail}")
                    QMessageBox.warning(self, "Embed test failed", detail)
                    return
                vectors = res.get("embeddings") or []
                dim = len(vectors[0]) if vectors and isinstance(vectors[0], list) else 0
                summary = f"{len(vectors)} vector(s) x {dim} dims in {elapsed_ms} ms"
                self.log_line(f"Embed test OK ({name}): {summary}")
                QMessageBox.information(self, "Embed test OK", f"Model: {name}\nResult: {summary}")

            try:
                QTimer.singleShot(0, done)
            except Exception:
                done()

        threading.Thread(target=worker, daemon=True, name="ollama-embed-test").start()

    def _render_kilo_extensions(self, payload: dict[str, Any]) -> None:
        rules = payload.get("kilo_rules") or []
        skills = payload.get("kilo_skills") or []
        mcp_data = payload.get("kilo_mcp") or {}
        mcp_count = sum(
            len(mcp_data.get(scope) or {})
            for scope in ("project", "global")
            if isinstance(mcp_data.get(scope), dict)
        )
        if hasattr(self, "kilo_rules_label"):
            summary_prefix = f"{len(rules)} rules · {len(skills)} skills · {mcp_count} MCP"
            if rules:
                names = [f"{r.get('scope')}: {r.get('name')}" for r in rules[:4]]
                extra = f" (+{len(rules) - 4} more)" if len(rules) > 4 else ""
                self.kilo_rules_label.setText(f"Kilo extensions ({summary_prefix}): " + ", ".join(names) + extra)
            else:
                self.kilo_rules_label.setText(f"Kilo extensions ({summary_prefix}): no rule files discovered")
        if hasattr(self, "rules_list"):
            self.rules_list.clear()
            for r in rules:
                if not isinstance(r, dict):
                    continue
                preview = str(r.get("preview") or "").strip()
                label = f"[{r.get('scope', 'project')}] {r.get('name', 'rule')}"
                if preview:
                    label += f" — {preview[:64]}"
                item = QListWidgetItem(label)
                item.setData(Qt.ItemDataRole.UserRole, r)
                self.rules_list.addItem(item)
            if self.rules_list.count() == 0:
                self.rules_list.addItem("No rule files (.kilorules, AGENTS.md, .kilocode/rules/*.md) found.")
        if hasattr(self, "mcp_list"):
            self.mcp_list.clear()
            count = 0
            for scope in ("project", "global"):
                servers = mcp_data.get(scope) or {}
                if not isinstance(servers, dict):
                    continue
                for srv_name, srv_cfg in servers.items():
                    if not isinstance(srv_cfg, dict):
                        continue
                    srv_type = str(srv_cfg.get("type") or ("remote" if srv_cfg.get("url") else "local"))
                    target = (
                        str(srv_cfg.get("url") or "")
                        if srv_type == "remote"
                        else " ".join(str(x) for x in (srv_cfg.get("command") or []))
                    )
                    enabled = "enabled" if srv_cfg.get("enabled", True) else "disabled"
                    item = QListWidgetItem(f"[{scope}] {srv_name} ({srv_type}, {enabled}) — {target}")
                    item.setData(Qt.ItemDataRole.UserRole, {"scope": scope, "name": srv_name, "config": srv_cfg})
                    self.mcp_list.addItem(item)
                    count += 1
            if count == 0:
                self.mcp_list.addItem("No MCP servers configured.")
        if hasattr(self, "skills_list"):
            self.skills_list.clear()
            for s in skills:
                if not isinstance(s, dict):
                    continue
                desc = str(s.get("description") or "").strip()
                label = f"[{s.get('scope', 'project')}] skill: {s.get('name', 'unnamed')}"
                if desc:
                    label += f" — {desc[:72]}"
                item = QListWidgetItem(label)
                item.setData(Qt.ItemDataRole.UserRole, s)
                self.skills_list.addItem(item)
            if self.skills_list.count() == 0:
                self.skills_list.addItem("No SKILL.md manifests (.kilocode/skills, .agents/skills) discovered.")

    def _resolve_kilo_target_path(self) -> Path | None:
        target_kind = str(self.kilo_target_combo.currentData() or "global")
        if target_kind == "project":
            if not self._workspace_root:
                QMessageBox.warning(self, "Kilo config", "Open a project first to modify a project Kilo config.")
                return None
            return default_project_config_path(Path(self._workspace_root))
        return default_global_config_path()

    def _confirm_jsonc_sidecar(self, cfg_path: Path) -> tuple[bool, bool]:
        if cfg_path.exists() and cfg_path.suffix.lower() == ".jsonc":
            answer = QMessageBox.warning(
                self,
                "Kilo config (JSONC)",
                f"Existing JSONC config found at {cfg_path}.\n\n"
                "Kali will NOT overwrite JSONC. It can write a JSON sidecar (kilo.json) next to it "
                "and leave JSONC untouched.\n\nContinue?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return False, False
            return True, True
        return True, False

    def add_mcp_server(self) -> None:
        cfg_path = self._resolve_kilo_target_path()
        if cfg_path is None:
            return
        dlg = QDialog(self)
        dlg.setWindowTitle("Add Kilo MCP Server")
        dlg.setMinimumWidth(440)
        form = QFormLayout(dlg)
        name_input = QLineEdit()
        name_input.setPlaceholderText("e.g. filesystem or github")
        type_combo = QComboBox()
        type_combo.addItem("local (stdio command)", "local")
        type_combo.addItem("remote (URL)", "remote")
        cmd_input = QLineEdit()
        cmd_input.setPlaceholderText("Command (e.g. npx) or https://... URL")
        args_input = QLineEdit()
        args_input.setPlaceholderText("Optional command args (e.g. -y @modelcontextprotocol/server-filesystem .)")
        enabled_chk = QCheckBox("Enabled")
        enabled_chk.setChecked(True)
        form.addRow("Server name", name_input)
        form.addRow("Transport", type_combo)
        form.addRow("Command / URL", cmd_input)
        form.addRow("Args", args_input)
        form.addRow("", enabled_chk)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dlg.accept)
        buttons.rejected.connect(dlg.reject)
        form.addRow(buttons)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        srv_name = name_input.text().strip()
        cmd_or_url = cmd_input.text().strip()
        if not srv_name or not cmd_or_url:
            QMessageBox.warning(self, "Add MCP Server", "Server name and command/URL are required.")
            return
        srv_type = str(type_combo.currentData() or "local")
        if srv_type == "remote":
            srv_cfg: dict[str, Any] = {"type": "remote", "url": cmd_or_url, "enabled": enabled_chk.isChecked()}
        else:
            extra_args = shlex.split(args_input.text().strip()) if args_input.text().strip() else []
            srv_cfg = {"type": "local", "command": [cmd_or_url, *extra_args], "enabled": enabled_chk.isChecked()}
        ok, sidecar = self._confirm_jsonc_sidecar(cfg_path)
        if not ok:
            return
        try:
            change = KiloConfigManager(cfg_path).upsert_mcp_server(
                srv_name,
                srv_cfg,
                allow_sidecar_for_jsonc=sidecar,
            )
            self.log_line(f"MCP server '{srv_name}' saved to {change.path}")
            self.refresh()
        except Exception as exc:
            QMessageBox.warning(self, "MCP update failed", str(exc))

    def remove_mcp_server(self) -> None:
        item = self.mcp_list.currentItem()
        data = item.data(Qt.ItemDataRole.UserRole) if item is not None else None
        if not isinstance(data, dict):
            QMessageBox.information(self, "Remove MCP Server", "Select a configured MCP server first.")
            return
        srv_name = str(data.get("name") or "")
        scope = str(data.get("scope") or "global")
        if scope == "project" and self._workspace_root:
            cfg_path = default_project_config_path(Path(self._workspace_root))
        else:
            cfg_path = default_global_config_path()
        answer = QMessageBox.question(
            self,
            "Remove MCP Server",
            f"Remove MCP server '{srv_name}' from {scope} Kilo config ({cfg_path})?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        ok, sidecar = self._confirm_jsonc_sidecar(cfg_path)
        if not ok:
            return
        try:
            change = KiloConfigManager(cfg_path).remove_mcp_server(
                srv_name,
                allow_sidecar_for_jsonc=sidecar,
            )
            self.log_line(f"Removed MCP server '{srv_name}' from {change.path}")
            self.refresh()
        except Exception as exc:
            QMessageBox.warning(self, "Remove MCP Server failed", str(exc))

    def edit_selected_rule(self) -> None:
        item = self.rules_list.currentItem() if hasattr(self, "rules_list") else None
        data = item.data(Qt.ItemDataRole.UserRole) if item is not None else None
        if not isinstance(data, dict) or not data.get("path"):
            QMessageBox.information(self, "Kilo Rule", "Select a discovered rule file first or create a new one.")
            return
        rule_path = Path(str(data["path"]))
        self._open_rule_editor_dialog(rule_path, read_rule_file(rule_path))

    def create_rule_file(self) -> None:
        if not self._workspace_root:
            QMessageBox.warning(self, "New Rule File", "Open a workspace folder first to create project rules.")
            return
        options = ["AGENTS.md", ".kilorules", ".kilocode/rules/project.md"]
        chosen, ok = QInputDialog.getItem(
            self,
            "New Kilo Rule File",
            "Choose rule file path (relative to project root):",
            options,
            0,
            True,
        )
        chosen = chosen.strip()
        if not ok or not chosen:
            return
        target = (Path(self._workspace_root) / chosen).resolve()
        try:
            target.relative_to(Path(self._workspace_root).resolve())
        except ValueError:
            QMessageBox.warning(self, "Invalid path", "Rule file must live inside the active project workspace.")
            return
        initial = read_rule_file(target) or f"# {target.name}\n\n- Follow repository coding style and test conventions.\n"
        self._open_rule_editor_dialog(target, initial)

    def _open_rule_editor_dialog(self, path: Path, content: str) -> None:
        dlg = QDialog(self)
        dlg.setWindowTitle(f"Rule Editor — {path.name}")
        dlg.resize(560, 400)
        lay = QVBoxLayout(dlg)
        path_lbl = QLabel(str(path))
        path_lbl.setObjectName("mutedLabel")
        path_lbl.setWordWrap(True)
        lay.addWidget(path_lbl)
        editor = QPlainTextEdit()
        editor.setPlainText(content)
        font = QFont("JetBrains Mono", 9)
        font.setStyleHint(QFont.StyleHint.Monospace)
        editor.setFont(font)
        lay.addWidget(editor, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dlg.accept)
        buttons.rejected.connect(dlg.reject)
        lay.addWidget(buttons)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            save_rule_file(path, editor.toPlainText())
            self.log_line(f"Saved Kilo rule file: {path}")
            self.refresh()
        except OSError as exc:
            QMessageBox.warning(self, "Save failed", str(exc))
