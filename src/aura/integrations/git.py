"""Git integration: thin subprocess adapter."""
from __future__ import annotations

import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


class GitError(Exception):
    pass


@dataclass
class GitStatusEntry:
    path: str
    index_status: str
    worktree_status: str
    renamed_from: str = ""


@dataclass
class GitStatus:
    branch: str = ""
    ahead: int = 0
    behind: int = 0
    entries: list[GitStatusEntry] = field(default_factory=list)


class GitAdapter:
    def __init__(self, cwd: str | Path) -> None:
        self.cwd = Path(cwd)

    def _run(self, args: list[str], check: bool = True, timeout: int = 30) -> subprocess.CompletedProcess:
        try:
            proc = subprocess.run(
                ["git", *args],
                cwd=str(self.cwd),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
            )
        except FileNotFoundError as exc:
            raise GitError("git command not found") from exc
        except subprocess.TimeoutExpired as exc:
            raise GitError(f"git timed out: {' '.join(args)}") from exc
        if check and proc.returncode != 0:
            err = proc.stderr.strip() or proc.stdout.strip()
            raise GitError(f"git {' '.join(args)} failed: {err}")
        return proc

    def is_repo(self) -> bool:
        try:
            r = self._run(["rev-parse", "--is-inside-work-tree"], check=False)
            return r.returncode == 0 and r.stdout.strip() == "true"
        except GitError:
            return False

    def status(self) -> GitStatus:
        if not self.is_repo():
            return GitStatus(branch="(not a git repository)")
        proc = self._run(["status", "--porcelain=v1", "--branch"])
        out = GitStatus()
        for line in proc.stdout.splitlines():
            if line.startswith("## "):
                branch_info = line[3:]
                out.branch = branch_info.split("...", 1)[0]
                if "ahead " in branch_info:
                    out.ahead = int(branch_info.split("ahead ", 1)[1].split(",", 1)[0].split("]", 1)[0])
                if "behind " in branch_info:
                    out.behind = int(branch_info.split("behind ", 1)[1].split(",", 1)[0].split("]", 1)[0])
                continue
            if len(line) < 4:
                continue
            x, y = line[0], line[1]
            rest = line[3:]
            renamed_from = ""
            if " -> " in rest:
                renamed_from, path = rest.split(" -> ", 1)
            else:
                path = rest
            out.entries.append(GitStatusEntry(path=path, index_status=x, worktree_status=y, renamed_from=renamed_from))
        return out

    def diff(self, path: str | None = None, staged: bool = False) -> str:
        args = ["diff", "--no-color", "--no-ext-diff"]
        if staged:
            args.append("--cached")
        if path:
            args.extend(["--", path])
        return self._run(args).stdout

    def diff_unstaged_for(self, path: str) -> str:
        return self.diff(path, staged=False)

    def diff_staged_for(self, path: str) -> str:
        return self.diff(path, staged=True)

    def log(self, n: int = 25) -> list[dict[str, Any]]:
        fmt = "%H%x1f%an%x1f%ad%x1f%s%x1f%d"
        proc = self._run(["log", f"--pretty=format:{fmt}", f"-n{n}", "--date=short"])
        out = []
        # One commit per line; fields are separated by the ASCII unit separator
        # so commit subjects containing spaces or tabs stay intact.
        for line in proc.stdout.splitlines():
            line = line.strip()
            if not line:
                continue
            parts = line.split("\x1f")
            if len(parts) < 4:
                continue
            out.append({
                "hash": parts[0],
                "author": parts[1],
                "date": parts[2],
                "subject": parts[3],
                "refs": parts[4] if len(parts) > 4 else "",
            })
        return out

    def branches(self) -> list[str]:
        proc = self._run(["branch", "--format=%(refname:short)"])
        return [b for b in proc.stdout.splitlines() if b]
