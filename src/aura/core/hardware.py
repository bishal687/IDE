"""Hardware capability detection for local-model recommendations.

Values are best-effort. Unknown values are represented as None and must be
surfaced as unknown in the UI, never guessed.
"""
from __future__ import annotations

import os
import platform
import shutil
import subprocess
from dataclasses import asdict, dataclass
from typing import Any


@dataclass
class HardwareSnapshot:
    os: str = ""
    cpu: str = ""
    cpu_cores: int | None = None
    ram_total_bytes: int | None = None
    ram_available_bytes: int | None = None
    disk_free_bytes: int | None = None
    gpus: list[dict[str, Any]] = None  # type: ignore[assignment]
    gpu_name: str = ""
    gpu_vram_bytes: int | None = None
    gpu_vendor: str = ""
    acceleration: str = "unknown"  # cuda/rocm/metal/cpu/unknown
    notes: list[str] = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if self.gpus is None:
            self.gpus = []
        if self.notes is None:
            self.notes = []

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def detect_hardware(path: str | None = None) -> HardwareSnapshot:
    snap = HardwareSnapshot(os=platform.platform(), cpu=platform.processor() or platform.machine())
    snap.cpu_cores = os.cpu_count()
    snap.disk_free_bytes = _disk_free(path or os.getcwd())
    _fill_memory(snap)
    _fill_gpu(snap)
    _fill_acceleration(snap)
    return snap


def _disk_free(path: str) -> int | None:
    try:
        return shutil.disk_usage(path).free
    except Exception:
        return None


def _fill_memory(snap: HardwareSnapshot) -> None:
    try:
        import ctypes

        class MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        stat = MEMORYSTATUSEX()
        stat.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):
            snap.ram_total_bytes = int(stat.ullTotalPhys)
            snap.ram_available_bytes = int(stat.ullAvailPhys)
            return
    except Exception:
        pass
    # POSIX fallback
    try:
        pages = os.sysconf("SC_PHYS_PAGES")
        page_size = os.sysconf("SC_PAGE_SIZE")
        snap.ram_total_bytes = int(pages * page_size)
    except Exception:
        snap.notes.append("RAM size unavailable")


def _fill_gpu(snap: HardwareSnapshot) -> None:
    # NVIDIA via nvidia-smi
    nvidia = shutil.which("nvidia-smi")
    if nvidia:
        try:
            proc = subprocess.run(
                [nvidia, "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"],
                capture_output=True, text=True, timeout=5, check=False,
            )
            lines = [raw_line.strip() for raw_line in (proc.stdout or "").splitlines() if raw_line.strip()]
            for line in lines:
                parts = [p.strip() for p in line.split(",")]
                name = parts[0] if parts else "NVIDIA GPU"
                vram = None
                if len(parts) > 1:
                    try:
                        vram = int(float(parts[1]) * 1024 * 1024)
                    except Exception:
                        vram = None
                snap.gpus.append({"name": name, "vram_bytes": vram, "vendor": "NVIDIA"})
        except Exception:
            pass
    # Windows generic GPU names
    if os.name == "nt" and not snap.gpus:
        try:
            proc = subprocess.run(
                [
                    "powershell",
                    "-NoProfile",
                    "-Command",
                    "Get-CimInstance Win32_VideoController "
                    "| Select-Object Name,AdapterRAM | ConvertTo-Json -Depth 4",
                ],
                capture_output=True, text=True, timeout=8, check=False,
            )
            raw = (proc.stdout or "").strip()
            if raw:
                data = json.loads(raw)
                items = data if isinstance(data, list) else [data]
                for item in items:
                    if not isinstance(item, dict):
                        continue
                    name = str(item.get("Name") or "")
                    ram = item.get("AdapterRAM")
                    vram = int(ram) if isinstance(ram, int) and ram > 0 else None
                    vendor = _vendor_from_name(name)
                    snap.gpus.append({"name": name, "vram_bytes": vram, "vendor": vendor})
        except Exception:
            snap.notes.append("GPU details unavailable")
    if snap.gpus:
        best = snap.gpus[0]
        snap.gpu_name = str(best.get("name") or "")
        vram = best.get("vram_bytes")
        snap.gpu_vram_bytes = int(vram) if isinstance(vram, int) and vram > 0 else None
        snap.gpu_vendor = str(best.get("vendor") or _vendor_from_name(snap.gpu_name))
        if snap.gpu_vram_bytes is None:
            snap.notes.append("GPU VRAM unavailable; integrated GPU memory may be shared.")


def _vendor_from_name(name: str) -> str:
    n = (name or "").lower()
    if "nvidia" in n:
        return "NVIDIA"
    if "amd" in n or "radeon" in n:
        return "AMD"
    if "intel" in n:
        return "Intel"
    if "apple" in n:
        return "Apple"
    if "qualcomm" in n or "adreno" in n:
        return "Qualcomm"
    return ""


def _fill_acceleration(snap: HardwareSnapshot) -> None:
    if any(g.get("vendor") == "NVIDIA" for g in snap.gpus) and shutil.which("nvidia-smi"):
        snap.acceleration = "cuda"
        return
    if platform.system() == "Darwin" and platform.machine() in {"arm64", "aarch64"}:
        snap.acceleration = "metal"
        return
    if any(g.get("vendor") == "AMD" for g in snap.gpus):
        snap.acceleration = "rocm-or-cpu"
        return
    snap.acceleration = "cpu-or-unknown"


import json  # noqa: E402 (used by GPU probe)
