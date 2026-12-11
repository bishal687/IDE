"""Local Ollama model-center panel.

Runs Ollama operations off the UI thread and exposes install/start/pull/delete
controls. No silent installs or model downloads.
"""
from __future__ import annotations

import threading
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
from aura.integrations.kilo_config import KiloConfigManager, default_global_config_path, default_project_config_path
from aura.integrations.ollama_runtime import OllamaRuntimeManager
from aura.ui.qt import (
    QAbstractItemView,
    QComboBox,
    QFont,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    Qt,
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
        for b in (
            self.refresh_btn,
            self.start_btn,
            self.stop_btn,
            self.install_help_btn,
            self.adopt_btn,
            self.clear_state_btn,
        ):
            b.setObjectName("compactButton")
            b.setProperty("danger" if b is self.stop_btn else "secondary", True)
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
                global_cfg = KiloConfigManager(default_global_config_path()).inspect_local_ollama()
                payload["kilo_global"] = global_cfg
                if self._workspace_root:
                    payload["kilo_project"] = KiloConfigManager(
                        default_project_config_path(Path(self._workspace_root))
                    ).inspect_local_ollama()
            except Exception as exc:
                payload["kilo_error"] = str(exc)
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
        if running:
            names = []
            for m in running:
                if isinstance(m, dict):
                    n = str(m.get('name') or m.get('model') or '')
                    if n:
                        names.append(n)
            self.running_label.setText("Loaded models: " + (", ".join(names) if names else "reported but unnamed"))
        else:
            self.running_label.setText("Loaded models: none reported")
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
            label = f"[{rec['fit_status']}] {rec['label']}"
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
            QMessageBox.information(self, "Model details", "\n".join(msg))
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
        try:
            res = self._mgr.load_model(name)
            self.log_line(f"Load {name}: {res}")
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
