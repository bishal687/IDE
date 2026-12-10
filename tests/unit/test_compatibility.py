from __future__ import annotations

from aura.core.compatibility import build_compatibility_report


def test_compatibility_report_handles_missing_components(monkeypatch) -> None:
    class FakeOllama:
        def __init__(self, base_url=""):
            pass
        def status(self):
            return type("S", (), {
                "installed": False,
                "version": "",
                "api_reachable": False,
                "models": [],
            })()

    class FakeKilo:
        def status(self, timeout=3):
            return type("S", (), {
                "available": False,
                "version": "",
                "acp_supported": False,
                "error": "not found",
            })()

    monkeypatch.setattr("aura.core.compatibility.OllamaRuntimeManager", FakeOllama)
    monkeypatch.setattr("aura.core.compatibility.KiloCLI", FakeKilo)

    report = build_compatibility_report()
    assert report.ollama_installed is False
    assert report.kilo_installed is False
    assert "Install Ollama" in report.recommended_action
