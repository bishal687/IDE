"""Curated local-model catalog and hardware-fit heuristics.

This catalog is intentionally conservative. It never claims a model is
agent-validated unless a real validation record says so.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from aura.core.hardware import HardwareSnapshot


@dataclass(frozen=True)
class ModelProfile:
    id: str
    label: str
    family: str
    parameter_billions: float | None
    disk_gb: float | None
    ram_gb_min: float | None
    vram_gb_min: float | None
    context_length: int
    output_limit: int
    tool_calling: str  # unknown/candidate/validated/limited
    intended_use: str
    notes: str
    recommended_roles: tuple[str, ...]
    default: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


CATALOG: list[ModelProfile] = [
    ModelProfile(
        id="qwen3-coder:30b",
        label="Qwen3 Coder 30B (Kilo recommended)",
        family="qwen3-coder",
        parameter_billions=30.0,
        disk_gb=18.0,
        ram_gb_min=32.0,
        vram_gb_min=24.0,
        context_length=32768,
        output_limit=8192,
        tool_calling="candidate",
        intended_use="Primary coding agent candidate for large repos and tool use.",
        notes=(
            "Kilo docs recommend this model. Large download; tool calling can still fail on some prompts. "
            "Verify on this machine before defaulting."
        ),
        recommended_roles=("coding_agent", "code_review"),
        default=False,
    ),
    ModelProfile(
        id="devstral:24b",
        label="Devstral 24B (alternative)",
        family="devstral",
        parameter_billions=24.0,
        disk_gb=14.0,
        ram_gb_min=32.0,
        vram_gb_min=20.0,
        context_length=32768,
        output_limit=8192,
        tool_calling="candidate",
        intended_use="Alternative coding-agent candidate.",
        notes="Kilo docs mention as alternative. Large download; validate tool use before relying on it.",
        recommended_roles=("coding_agent",),
        default=False,
    ),
    ModelProfile(
        id="qwen2.5-coder:14b",
        label="Qwen2.5 Coder 14B",
        family="qwen2.5-coder",
        parameter_billions=14.0,
        disk_gb=9.0,
        ram_gb_min=20.0,
        vram_gb_min=12.0,
        context_length=32768,
        output_limit=8192,
        tool_calling="candidate",
        intended_use="Strong mid-size local coding agent for 16-24GB VRAM systems.",
        notes="Sweet spot between 7B and 30B for multi-file refactors and tool calling.",
        recommended_roles=("coding_agent", "code_review"),
        default=False,
    ),
    ModelProfile(
        id="qwen2.5-coder:7b",
        label="Qwen2.5 Coder 7B",
        family="qwen2.5-coder",
        parameter_billions=7.0,
        disk_gb=5.0,
        ram_gb_min=16.0,
        vram_gb_min=8.0,
        context_length=32768,
        output_limit=4096,
        tool_calling="limited",
        intended_use="Balanced local coding model for constrained hardware.",
        notes="More practical on 16GB machines, but agent/tool reliability must be tested.",
        recommended_roles=("coding_agent", "fast_assistant"),
        default=True,
    ),
    ModelProfile(
        id="qwen2.5-coder:3b",
        label="Qwen2.5 Coder 3B",
        family="qwen2.5-coder",
        parameter_billions=3.0,
        disk_gb=2.5,
        ram_gb_min=8.0,
        vram_gb_min=4.0,
        context_length=32768,
        output_limit=4096,
        tool_calling="limited",
        intended_use="Lightweight local assistant for small edits and explanations.",
        notes="Fast/lightweight; not reliable for complex multi-tool agent workflows.",
        recommended_roles=("fast_assistant", "prompt_enhancement"),
        default=False,
    ),
    ModelProfile(
        id="qwen2.5-coder:1.5b",
        label="Qwen2.5 Coder 1.5B (ultra-fast)",
        family="qwen2.5-coder",
        parameter_billions=1.5,
        disk_gb=1.1,
        ram_gb_min=4.0,
        vram_gb_min=2.0,
        context_length=32768,
        output_limit=2048,
        tool_calling="limited",
        intended_use="Ultra-fast prompt enhancement, quick inline explanations, and CPU fallback.",
        notes="Minimal footprint; best for prompt enhancement and fast Q&A.",
        recommended_roles=("prompt_enhancement", "fast_assistant"),
        default=False,
    ),
    ModelProfile(
        id="codestral:22b",
        label="Codestral 22B",
        family="codestral",
        parameter_billions=22.0,
        disk_gb=13.0,
        ram_gb_min=24.0,
        vram_gb_min=16.0,
        context_length=32768,
        output_limit=8192,
        tool_calling="candidate",
        intended_use="High-quality code generation, review, and documentation.",
        notes="Strong code completion and refactoring quality; validate tool calls locally.",
        recommended_roles=("code_review", "documentation"),
        default=False,
    ),
    ModelProfile(
        id="deepseek-r1:8b",
        label="DeepSeek R1 8B (reasoning)",
        family="deepseek-r1",
        parameter_billions=8.0,
        disk_gb=5.0,
        ram_gb_min=16.0,
        vram_gb_min=8.0,
        context_length=32768,
        output_limit=8192,
        tool_calling="limited",
        intended_use="Local architecture planning, debugging analysis, and code review.",
        notes="Reasoning-oriented model; great for Plan/Ask/Code Review.",
        recommended_roles=("code_review", "documentation"),
        default=False,
    ),
    ModelProfile(
        id="llama3.2:3b",
        label="Llama 3.2 3B",
        family="llama3.2",
        parameter_billions=3.0,
        disk_gb=2.0,
        ram_gb_min=8.0,
        vram_gb_min=4.0,
        context_length=128000,
        output_limit=4096,
        tool_calling="limited",
        intended_use="Lightweight general assistant.",
        notes="General-purpose small model; coding-agent tool use is not guaranteed.",
        recommended_roles=("fast_assistant", "documentation"),
        default=False,
    ),
    ModelProfile(
        id="nomic-embed-text",
        label="Nomic Embed Text (embeddings)",
        family="nomic-bert",
        parameter_billions=0.14,
        disk_gb=0.3,
        ram_gb_min=2.0,
        vram_gb_min=1.0,
        context_length=8192,
        output_limit=0,
        tool_calling="none",
        intended_use="Local semantic embeddings for codebase search and indexing.",
        notes="Dedicated embedding model (/api/embed); not for chat completion.",
        recommended_roles=("documentation",),
        default=False,
    ),
]


def recommend_profiles(hardware: HardwareSnapshot) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    ram_gb = (hardware.ram_total_bytes or 0) / (1024 ** 3) if hardware.ram_total_bytes else None
    disk_gb = (hardware.disk_free_bytes or 0) / (1024 ** 3) if hardware.disk_free_bytes else None
    vram_gb = (hardware.gpu_vram_bytes or 0) / (1024 ** 3) if hardware.gpu_vram_bytes else None
    for profile in CATALOG:
        reasons: list[str] = []
        status = "compatible"
        if ram_gb is None:
            status = "unknown"
            reasons.append("RAM unknown")
        elif profile.ram_gb_min and ram_gb < profile.ram_gb_min:
            status = "too_heavy"
            reasons.append(f"Needs ~{profile.ram_gb_min:.0f} GB RAM; detected {ram_gb:.1f} GB")
        if disk_gb is None:
            if status == "compatible":
                status = "unknown"
            reasons.append("Disk space unknown")
        elif profile.disk_gb and disk_gb < profile.disk_gb + 5:
            status = "too_heavy" if status == "compatible" else status
            reasons.append(f"Needs ~{profile.disk_gb:.0f} GB download + headroom; {disk_gb:.1f} GB free")
        if profile.vram_gb_min and vram_gb is not None and vram_gb < profile.vram_gb_min:
            reasons.append(
                f"GPU VRAM {vram_gb:.1f} GB is below preferred {profile.vram_gb_min:.0f} GB; CPU/offload may be slow"
            )
        elif profile.vram_gb_min and vram_gb is None:
            reasons.append("GPU VRAM unknown; CPU/offload performance may be slow")
        out.append({
            **profile.to_dict(),
            "fit_status": status,
            "fit_reasons": reasons,
        })
    # Sort: compatible defaults first, then compatible, unknown, too_heavy.
    rank = {"compatible": 0, "unknown": 1, "too_heavy": 2}
    out.sort(key=lambda x: (rank.get(x["fit_status"], 9), 0 if x["default"] else 1, x.get("disk_gb") or 0))
    return out
