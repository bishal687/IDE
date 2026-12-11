"""Workspace-scoped tools for the agent."""
from __future__ import annotations

import os
import shutil
import sys
import time
import uuid
from pathlib import Path
from typing import Any

from aura.core.process_supervisor import ProcessSupervisor
from aura.core.workspace import WorkspaceManager

MIN_COMMAND_TIMEOUT = 5
MAX_COMMAND_TIMEOUT = 600

IGNORE_DIRS = {
    ".git", "__pycache__", "node_modules", ".venv", "venv", "dist", "build",
    ".pytest_cache", ".mypy_cache", ".ruff_cache", ".idea", ".vscode", ".next", ".cache",
    ".aura",
}


class ToolError(Exception):
    pass


class AgentTools:
    def __init__(
        self,
        workspace: WorkspaceManager,
        process_supervisor: ProcessSupervisor | None = None,
    ) -> None:
        self.workspace = workspace
        self.process_supervisor = process_supervisor or ProcessSupervisor()

    def _root(self) -> Path:
        if self.workspace.root is None:
            raise ToolError("No workspace open")
        return self.workspace.root

    def _backup(self, target: Path) -> str | None:
        if not target.exists() or not target.is_file():
            return None
        backup_dir = self._root() / ".aura" / "backups"
        backup_dir.mkdir(parents=True, exist_ok=True)
        ts = time.strftime("%Y%m%d-%H%M%S")
        rel = target.resolve().relative_to(self._root()).as_posix().replace("/", "__")
        backup = backup_dir / f"{rel}.{ts}.bak"
        shutil.copy2(target, backup)
        return str(backup.relative_to(self._root()))

    def list_files(self, path: str = ".", max_depth: int = 4, max_entries: int = 500) -> dict[str, Any]:
        root = self._root()
        target = self.workspace.resolve(path)
        entries: list[str] = []
        base_depth = len(target.parts)
        for dirpath, dirs, files in os.walk(target):
            dirs[:] = [d for d in dirs if d not in IGNORE_DIRS]
            depth = len(Path(dirpath).parts) - base_depth
            if depth > max_depth:
                dirs[:] = []
                continue
            rel_dir = Path(dirpath).resolve().relative_to(root)
            for f in sorted(files):
                entries.append((rel_dir / f).as_posix())
                if len(entries) >= max_entries:
                    return {"entries": entries, "truncated": True}
        entries.sort()
        return {"entries": entries, "truncated": False}

    def get_file_info(self, path: str) -> dict[str, Any]:
        target = self.workspace.resolve(path)
        if not target.exists():
            raise ToolError(f"Path not found: {path}")
        stat = target.stat()
        info = {
            "path": target.resolve().relative_to(self._root()).as_posix(),
            "exists": True,
            "is_file": target.is_file(),
            "is_dir": target.is_dir(),
            "size": stat.st_size,
            "modified": stat.st_mtime,
        }
        if target.is_file() and stat.st_size <= 200000:
            try:
                text = target.read_text(encoding="utf-8")
                info["encoding"] = "utf-8"
                info["lines"] = len(text.splitlines())
            except Exception:
                info["encoding"] = "unknown"
        return info

    def read_file(self, path: str, start_line: int = 1, end_line: int = -1) -> dict[str, Any]:
        target = self.workspace.resolve(path)
        if not target.exists() or not target.is_file():
            raise ToolError(f"File not found: {path}")
        text = target.read_text(encoding="utf-8", errors="replace")
        lines = text.splitlines()
        start = max(1, start_line)
        end = len(lines) if end_line < 1 else min(end_line, len(lines))
        return {
            "path": target.resolve().relative_to(self._root()).as_posix(),
            "start_line": start, "end_line": end, "total_lines": len(lines),
            "content": "\n".join(lines[start - 1:end]),
        }

    def write_file(self, path: str, content: str) -> dict[str, Any]:
        target = self.workspace.resolve(path)
        backup = self._backup(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        return {"path": target.resolve().relative_to(self._root()).as_posix(), "bytes": len(content.encode("utf-8")), "backup": backup}

    def edit_file(self, path: str, old_text: str, new_text: str) -> dict[str, Any]:
        target = self.workspace.resolve(path)
        if not target.exists() or not target.is_file():
            raise ToolError(f"File not found: {path}")
        text = target.read_text(encoding="utf-8", errors="replace")
        if old_text not in text:
            raise ToolError("old_text not found in file")
        if text.count(old_text) > 1:
            raise ToolError("old_text matches multiple locations; provide more context")
        backup = self._backup(target)
        updated = text.replace(old_text, new_text, 1)
        target.write_text(updated, encoding="utf-8")
        return {"path": target.resolve().relative_to(self._root()).as_posix(), "backup": backup, "replaced": True}

    def delete_file(self, path: str) -> dict[str, Any]:
        target = self.workspace.resolve(path)
        if not target.exists():
            raise ToolError(f"Path not found: {path}")
        backup = self._backup(target) if target.is_file() else None
        if target.is_dir():
            shutil.rmtree(target)
        else:
            target.unlink()
        return {"path": target.resolve().relative_to(self._root()).as_posix(), "deleted": True, "backup": backup}

    def restore_backup(self, path: str, backup: str | None) -> bool:
        """Restore one file from a checkpoint backup, or remove a created file."""
        target = self.workspace.resolve(path)
        if backup:
            source = self.workspace.resolve(backup)
            if not source.exists() or not source.is_file():
                raise ToolError(f"Backup not found: {backup}")
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
            return True
        if target.exists() and target.is_file():
            target.unlink()
        return True

    def search_files(self, pattern: str, path: str = ".", max_results: int = 200) -> dict[str, Any]:
        root = self._root()
        target = self.workspace.resolve(path)
        pat = pattern.lower().replace("*", "")
        results = []
        for dirpath, dirs, files in os.walk(target):
            dirs[:] = [d for d in dirs if d not in IGNORE_DIRS]
            for name in sorted(files):
                if pat in name.lower() or pattern == "*":
                    rel = (Path(dirpath) / name).resolve().relative_to(root).as_posix()
                    results.append(rel)
                    if len(results) >= max_results:
                        return {"results": results, "truncated": True}
        return {"results": results, "truncated": False}

    def search_code(self, query: str, path: str = ".", max_results: int = 100) -> dict[str, Any]:
        root = self._root()
        target = self.workspace.resolve(path)
        results = []
        q = query.lower()
        for dirpath, dirs, files in os.walk(target):
            dirs[:] = [d for d in dirs if d not in IGNORE_DIRS]
            for name in files:
                fp = Path(dirpath) / name
                try:
                    if fp.stat().st_size > 1_000_000:
                        continue
                    text = fp.read_text(encoding="utf-8", errors="ignore")
                except Exception:
                    continue
                for i, line in enumerate(text.splitlines(), 1):
                    if q in line.lower():
                        rel = fp.resolve().relative_to(root).as_posix()
                        results.append({"path": rel, "line": i, "text": line.strip()[:300]})
                        if len(results) >= max_results:
                            return {"results": results, "truncated": True}
        return {"results": results, "truncated": False}

    def run_command(self, command: str, timeout: int = 120) -> dict[str, Any]:
        """Run a command through the shared supervisor and return its result."""
        timeout = self._clamp_timeout(timeout)
        root = self._root()
        session = self.process_supervisor.start(
            command,
            cwd=str(root),
            title="Agent command",
            timeout=timeout,
            scope="agent",
        )
        return self._collect(session.id, command, timeout)

    def _clamp_timeout(self, timeout: int) -> int:
        """Clamp a requested timeout into the supported [5, 600] second range."""
        try:
            value = int(timeout)
        except (TypeError, ValueError):
            value = 120
        return max(MIN_COMMAND_TIMEOUT, min(MAX_COMMAND_TIMEOUT, value))

    def _collect(self, session_id: str, command: str, timeout: int) -> dict[str, Any]:
        result = self.process_supervisor.wait(session_id, timeout=timeout + 10)
        if result is None:
            self.process_supervisor.stop(session_id)
            raise ToolError(f"Command did not finish within {timeout}s")
        return {
            "command": command,
            "command_id": result.id,
            "exit_code": result.exit_code if result.exit_code is not None else -1,
            "stdout": "".join(result.stdout)[-12000:],
            "stderr": "".join(result.stderr)[-12000:],
            "timed_out": result.timed_out,
            "cancelled": result.cancelled,
        }

    def _run_argv(self, argv: list[str], display: str, timeout: int, title: str) -> dict[str, Any]:
        """Run an argument vector without a shell and collect its result."""
        timeout = self._clamp_timeout(timeout)
        root = self._root()
        session = self.process_supervisor.start(
            display,
            cwd=str(root),
            title=title,
            timeout=timeout,
            scope="agent",
            argv=argv,
        )
        return self._collect(session.id, display, timeout)

    def run_python(self, code: str = "", file: str = "", timeout: int = 120) -> dict[str, Any]:
        """Run Python code or a workspace file without invoking a shell."""
        if file:
            target = self.workspace.resolve(file)
            argv = [sys.executable, str(target)]
            display = f'"{sys.executable}" "{target}"'
        elif code:
            root = self._root()
            tmp_dir = root / ".aura" / "tmp"
            tmp_dir.mkdir(parents=True, exist_ok=True)
            script = tmp_dir / f"{uuid.uuid4().hex}.py"
            script.write_text(code, encoding="utf-8")
            argv = [sys.executable, str(script)]
            display = f'"{sys.executable}" "{script}"'
        else:
            raise ToolError("Provide code or file")
        return self._run_argv(argv, display, timeout, "Agent python")

    def run_project(self, command: str = "", timeout: int = 120) -> dict[str, Any]:
        if command:
            return self.run_command(command, timeout=timeout)
        root = self._root()
        pyproject = root / "pyproject.toml"
        pkgjson = root / "package.json"
        if pyproject.exists():
            return self.run_command(f'"{sys.executable}" -m pytest -q', timeout=timeout)
        if pkgjson.exists():
            return self.run_command("npm test", timeout=timeout)
        return {"command": "", "exit_code": -1, "stdout": "", "stderr": "No known project run command"}

    def get_command_output(self, command_id: str) -> dict[str, Any]:
        result = self.process_supervisor.get(command_id)
        if result is None:
            raise ToolError(f"Unknown command id: {command_id}")
        return {
            "command_id": command_id,
            "command": result.command,
            "done": result.finished_at is not None,
            "exit_code": result.exit_code,
            "output": self.process_supervisor.output(command_id)[-12000:],
        }

    def stop_command(self, command_id: str) -> dict[str, Any]:
        result = self.process_supervisor.get(command_id)
        if result is None:
            raise ToolError(f"Unknown command id: {command_id}")
        stopped = self.process_supervisor.stop(command_id)
        return {
            "command_id": command_id,
            "stopped": stopped,
            "exit_code": result.exit_code,
        }

    def get_workspace_info(self) -> dict[str, Any]:
        root = self._root()
        return {"root": str(root), "name": root.name}

    def git_status(self, path: str = ".") -> dict[str, Any]:
        """Return repository branch and changed file entries for the active workspace."""
        root = self._root()
        target = self.workspace.resolve(path) if path and path != "." else root
        from aura.integrations.git import GitAdapter

        adapter = GitAdapter(str(target if target.is_dir() else root))
        if not adapter.is_repo():
            return {"is_repo": False, "branch": "", "entries": [], "error": "Not a git repository"}
        st = adapter.status()
        entries = [
            {
                "path": e.path,
                "index_status": e.index_status,
                "worktree_status": e.worktree_status,
                "staged": e.index_status not in (" ", "?"),
            }
            for e in st.entries[:200]
        ]
        return {
            "is_repo": True,
            "branch": st.branch or "HEAD",
            "count": len(st.entries),
            "truncated": len(st.entries) > 200,
            "entries": entries,
        }

    def git_diff(self, path: str = "", staged: bool = False) -> dict[str, Any]:
        """Return unified Git diff for the workspace or a single file."""
        root = self._root()
        from aura.integrations.git import GitAdapter

        adapter = GitAdapter(str(root))
        if not adapter.is_repo():
            return {"is_repo": False, "diff": "", "error": "Not a git repository"}
        rel = ""
        if path:
            target = self.workspace.resolve(path)
            rel = target.resolve().relative_to(root).as_posix()
        diff_text = adapter.diff(path=rel or None, staged=bool(staged))
        return {
            "is_repo": True,
            "path": rel,
            "staged": bool(staged),
            "diff": diff_text[:24000],
            "truncated": len(diff_text) > 24000,
        }


TOOL_SCHEMAS: list[dict[str, Any]] = [
    {"type": "function", "function": {"name": "list_files", "description": "List files in workspace.", "parameters": {"type": "object", "properties": {"path": {"type": "string", "default": "."}, "max_depth": {"type": "integer", "default": 4}}, "required": []}}},
    {"type": "function", "function": {"name": "get_file_info", "description": "Get file metadata.", "parameters": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}}},
    {"type": "function", "function": {"name": "read_file", "description": "Read file contents.", "parameters": {"type": "object", "properties": {"path": {"type": "string"}, "start_line": {"type": "integer", "default": 1}, "end_line": {"type": "integer", "default": -1}}, "required": ["path"]}}},
    {"type": "function", "function": {"name": "write_file", "description": "Write/create file. Creates backup for existing files.", "parameters": {"type": "object", "properties": {"path": {"type": "string"}, "content": {"type": "string"}}, "required": ["path", "content"]}}},
    {"type": "function", "function": {"name": "edit_file", "description": "Replace exact old_text with new_text in a file. Prefer for small edits.", "parameters": {"type": "object", "properties": {"path": {"type": "string"}, "old_text": {"type": "string"}, "new_text": {"type": "string"}}, "required": ["path", "old_text", "new_text"]}}},
    {"type": "function", "function": {"name": "delete_file", "description": "Delete a file or directory. Risky; requires approval.", "parameters": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}}},
    {"type": "function", "function": {"name": "search_files", "description": "Find files by name pattern.", "parameters": {"type": "object", "properties": {"pattern": {"type": "string"}, "path": {"type": "string", "default": "."}}, "required": ["pattern"]}}},
    {"type": "function", "function": {"name": "search_code", "description": "Search text in workspace files.", "parameters": {"type": "object", "properties": {"query": {"type": "string"}, "path": {"type": "string", "default": "."}}, "required": ["query"]}}},
    {"type": "function", "function": {"name": "git_status", "description": "Inspect Git branch and working tree status.", "parameters": {"type": "object", "properties": {"path": {"type": "string", "default": "."}}, "required": []}}},
    {"type": "function", "function": {"name": "git_diff", "description": "Inspect unified Git diff for workspace or file.", "parameters": {"type": "object", "properties": {"path": {"type": "string", "default": ""}, "staged": {"type": "boolean", "default": False}}, "required": []}}},
    {"type": "function", "function": {"name": "run_command", "description": "Run shell command in workspace. Risky; requires approval.", "parameters": {"type": "object", "properties": {"command": {"type": "string"}, "timeout": {"type": "integer", "default": 120}}, "required": ["command"]}}},
    {"type": "function", "function": {"name": "run_python", "description": "Run Python code or file in workspace. Requires approval.", "parameters": {"type": "object", "properties": {"code": {"type": "string", "default": ""}, "file": {"type": "string", "default": ""}, "timeout": {"type": "integer", "default": 120}}, "required": []}}},
    {"type": "function", "function": {"name": "run_project", "description": "Run project default command or provided command. Requires approval.", "parameters": {"type": "object", "properties": {"command": {"type": "string", "default": ""}, "timeout": {"type": "integer", "default": 120}}, "required": []}}},
    {"type": "function", "function": {"name": "get_command_output", "description": "Get output/status for an async command id.", "parameters": {"type": "object", "properties": {"command_id": {"type": "string"}}, "required": ["command_id"]}}},
    {"type": "function", "function": {"name": "stop_command", "description": "Stop a running async command.", "parameters": {"type": "object", "properties": {"command_id": {"type": "string"}}, "required": ["command_id"]}}},
]

RISKY_TOOLS = {"write_file", "edit_file", "delete_file", "run_command", "run_python", "run_project", "stop_command"}
