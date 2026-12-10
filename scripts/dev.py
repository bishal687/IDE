"""Local development launcher with optional auto-restart.

Usage:
    python scripts/dev.py              # run, restart on change when watchfiles exists
    python scripts/dev.py --no-reload  # plain run
    python scripts/dev.py --reload     # fail if watchfiles is missing

Nothing here is needed for a release build; this is a local-only helper.
"""
from __future__ import annotations

import argparse
import atexit
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"


def _env() -> dict[str, str]:
    env = os.environ.copy()
    parts = [str(SRC)]
    if env.get("PYTHONPATH"):
        parts.append(env["PYTHONPATH"])
    env["PYTHONPATH"] = os.pathsep.join(parts)
    return env


def _start() -> subprocess.Popen[bytes]:
    return subprocess.Popen([sys.executable, "-m", "aura"], cwd=ROOT, env=_env())


def _stop(proc: subprocess.Popen[bytes]) -> None:
    if proc.poll() is not None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=5)


def main() -> int:
    parser = argparse.ArgumentParser(description="Run AURA IDE locally.")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--reload", action="store_true", help="Restart on source changes.")
    group.add_argument("--no-reload", action="store_true", help="Disable auto-restart.")
    args = parser.parse_args()

    proc = _start()
    # Never leave the app behind when this launcher exits normally.
    atexit.register(lambda: _stop(proc))
    if args.no_reload:
        return proc.wait()

    try:
        from watchfiles import watch
    except ImportError:
        if args.reload:
            print("watchfiles is not installed. Run: python -m pip install -e .[dev]")
            _stop(proc)
            return 1
        print("[dev] watchfiles not installed - running without auto-restart.")
        print("[dev] install dev extras to enable reload: pip install -e .[dev]")
        return proc.wait()

    print(f"[dev] watching {SRC} - save a file to restart the app. Ctrl+C to stop.")
    try:
        while True:
            for changes in watch(SRC, stop_event=None, rust_timeout=1000, yield_on_timeout=True):
                if not changes:
                    continue
                if proc.poll() is not None:
                    print("[dev] app exited - waiting for a change to restart.")
                else:
                    print("[dev] change detected - restarting.")
                _stop(proc)
                time.sleep(0.15)
                proc = _start()
    except KeyboardInterrupt:
        print("\n[dev] stopping.")
        _stop(proc)
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
