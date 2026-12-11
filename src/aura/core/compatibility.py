"""Version/compatibility reporting for local AI stack."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from aura.integrations.kilo_cli import KiloCLI
from aura.integrations.ollama_runtime import OllamaRuntimeManager


@dataclass
class CompatibilityReport:
    ollama_installed: bool = False
    ollama_version: str = ""
    ollama_api_reachable: bool = False
    ollama_models_installed: int = 0
    kilo_installed: bool = False
    kilo_version: str = ""
    kilo_acp_supported: bool = False
    recommended_action: str = ""
    warnings: list[str] = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if self.warnings is None:
            self.warnings = []

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def build_compatibility_report(base_url: str = "http://127.0.0.1:11434") -> CompatibilityReport:
    report = CompatibilityReport()
    try:
        ollama = OllamaRuntimeManager(base_url=base_url).status()
        report.ollama_installed = ollama.installed
        report.ollama_version = ollama.version
        report.ollama_api_reachable = ollama.api_reachable
        report.ollama_models_installed = len(ollama.models)
    except Exception as exc:
        report.warnings.append(f"Ollama check failed: {exc}")

    try:
        kilo = KiloCLI().status(timeout=3)
        report.kilo_installed = kilo.available
        report.kilo_version = kilo.version
        report.kilo_acp_supported = bool(kilo.acp_supported)
        if kilo.error and not kilo.available:
            report.warnings.append(f"Kilo: {kilo.error}")
    except Exception as exc:
        report.warnings.append(f"Kilo check failed: {exc}")

    if not report.ollama_installed:
        report.recommended_action = "Install Ollama from the official download page, then refresh."
    elif not report.ollama_api_reachable:
        report.recommended_action = "Start Ollama service (Kali can start a managed local process)."
    elif report.ollama_models_installed == 0:
        report.recommended_action = "Download a hardware-compatible local model before using local agent mode."
    elif not report.kilo_installed:
        report.recommended_action = "Install/configure Kilo CLI to use Kilo agent mode."
    elif not report.kilo_acp_supported:
        report.recommended_action = "Kilo CLI detected but ACP support not confirmed; legacy mode may be limited."
    else:
        report.recommended_action = (
            "Local Ollama and Kilo ACP detected. "
            "Validate tool-calling with a selected model before relying on agent mode."
        )

    if report.ollama_installed and "0.40" not in (report.ollama_version or ""):
        report.warnings.append("Ollama version differs from tested 0.40.x; run smoke tests before relying on it.")
    return report
