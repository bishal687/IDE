"""Incremental code index for fast symbol and text search.

Provides fast searching across project files with change-based
invalidation and support for symbol extraction.
"""
from __future__ import annotations

import hashlib
import json
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from platformdirs import user_data_dir

APP_NAME = "AURA_IDE"
APP_AUTHOR = "AURA"

# Default ignore patterns
DEFAULT_IGNORE_PATTERNS = [
    ".git",
    "__pycache__",
    "node_modules",
    ".venv",
    "venv",
    "dist",
    "build",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".idea",
    ".vscode",
    ".next",
    ".cache",
    ".aura",
]


@dataclass
class IndexedFile:
    """Information about an indexed file."""

    path: str  # Relative to project root
    sha256: str
    indexed_at: float
    size: int
    language: str


@dataclass
class Symbol:
    """A code symbol (function, class, variable, etc.)."""

    name: str
    kind: str  # function, class, variable, method, etc.
    file_path: str
    line: int
    signature: str = ""


@dataclass
class IndexState:
    """State of the code index."""

    files: dict[str, IndexedFile] = field(default_factory=dict)
    symbols: list[Symbol] = field(default_factory=list)
    last_indexed: float = 0.0
    project_root: str = ""


class CodeIndex:
    """Incremental code index for fast search.

    - Tracks file hashes to detect changes
    - Re-indexes only changed files
    - Extracts symbols using regex patterns
    - Supports full-text search and symbol lookup
    """

    def __init__(self, project_root: Path, data_dir: Path | None = None) -> None:
        self.project_root = Path(project_root).resolve()
        if data_dir is None:
            data_dir = Path(user_data_dir(APP_NAME, APP_AUTHOR))
        self._data_dir = data_dir
        self._data_dir.mkdir(parents=True, exist_ok=True)
        self._index_file = self._data_dir / f"index_{self._hash_path(self.project_root)}.json"
        self._state = IndexState(project_root=str(self.project_root))
        self._ignore_patterns = DEFAULT_IGNORE_PATTERNS.copy()
        self._load()

    def _hash_path(self, path: Path) -> str:
        """Generate a hash for a path to use in filenames."""
        return hashlib.md5(str(path).encode()).hexdigest()[:16]

    def _sha256(self, path: Path) -> str:
        """Calculate SHA256 hash of a file."""
        hasher = hashlib.sha256()
        with path.open("rb") as f:
            for chunk in iter(lambda: f.read(8192), b""):
                hasher.update(chunk)
        return hasher.hexdigest()

    def _should_ignore(self, path: Path) -> bool:
        """Check if a path should be ignored."""
        rel_path = str(path.relative_to(self.project_root))
        for pattern in self._ignore_patterns:
            if pattern in rel_path:
                return True
        return False

    def _detect_language(self, path: Path) -> str:
        """Detect the programming language of a file."""
        ext = path.suffix.lower()
        lang_map = {
            ".py": "python",
            ".js": "javascript",
            ".jsx": "javascript",
            ".ts": "typescript",
            ".tsx": "typescript",
            ".rs": "rust",
            ".go": "go",
            ".java": "java",
            ".c": "c",
            ".cpp": "cpp",
            ".cc": "cpp",
            ".cxx": "cpp",
            ".h": "c",
            ".hpp": "cpp",
            ".cs": "csharp",
            ".rb": "ruby",
            ".php": "php",
            ".swift": "swift",
            ".kt": "kotlin",
            ".scala": "scala",
            ".sh": "shell",
            ".json": "json",
            ".yaml": "yaml",
            ".yml": "yaml",
            ".toml": "toml",
            ".xml": "xml",
            ".html": "html",
            ".css": "css",
            ".md": "markdown",
        }
        return lang_map.get(ext, "text")

    def _extract_symbols(self, path: Path, content: str, language: str) -> list[Symbol]:
        """Extract symbols from file content using regex patterns."""
        symbols = []
        lines = content.splitlines()

        patterns = {
            "python": [
                (r"def\s+(\w+)\s*\(", "function"),
                (r"class\s+(\w+)", "class"),
                (r"^(\w+)\s*=", "variable"),
            ],
            "javascript": [
                (r"function\s+(\w+)\s*\(", "function"),
                (r"const\s+(\w+)\s*=", "variable"),
                (r"let\s+(\w+)\s*=", "variable"),
                (r"class\s+(\w+)", "class"),
            ],
            "typescript": [
                (r"function\s+(\w+)\s*\(", "function"),
                (r"const\s+(\w+)\s*[:=]", "variable"),
                (r"let\s+(\w+)\s*[:=]", "variable"),
                (r"class\s+(\w+)", "class"),
                (r"interface\s+(\w+)", "interface"),
            ],
            "rust": [
                (r"fn\s+(\w+)\s*\(", "function"),
                (r"struct\s+(\w+)", "struct"),
                (r"impl\s+(\w+)", "impl"),
                (r"let\s+(mut\s+)?(\w+)", "variable"),
            ],
            "go": [
                (r"func\s+(\w+)\s*\(", "function"),
                (r"type\s+(\w+)\s+struct", "struct"),
                (r"var\s+(\w+)", "variable"),
            ],
        }

        lang_patterns = patterns.get(language, [])

        for line_num, line in enumerate(lines, 1):
            for pattern, kind in lang_patterns:
                match = re.search(pattern, line)
                if match:
                    name = match.group(1)
                    symbols.append(
                        Symbol(
                            name=name,
                            kind=kind,
                            file_path=str(path.relative_to(self.project_root)),
                            line=line_num,
                            signature=line.strip(),
                        )
                    )

        return symbols

    def _load(self) -> None:
        """Load index state from disk."""
        if not self._index_file.exists():
            return

        try:
            data = json.loads(self._index_file.read_text(encoding="utf-8"))
            self._state = IndexState(
                project_root=data.get("project_root", str(self.project_root)),
                last_indexed=data.get("last_indexed", 0.0),
            )
            for file_data in data.get("files", []):
                self._state.files[file_data["path"]] = IndexedFile(**file_data)
            for sym_data in data.get("symbols", []):
                self._state.symbols.append(Symbol(**sym_data))
        except Exception:
            self._state = IndexState(project_root=str(self.project_root))

    def _save(self) -> None:
        """Save index state to disk."""
        data = {
            "project_root": self._state.project_root,
            "last_indexed": self._state.last_indexed,
            "files": [
                {
                    "path": f.path,
                    "sha256": f.sha256,
                    "indexed_at": f.indexed_at,
                    "size": f.size,
                    "language": f.language,
                }
                for f in self._state.files.values()
            ],
            "symbols": [
                {
                    "name": s.name,
                    "kind": s.kind,
                    "file_path": s.file_path,
                    "line": s.line,
                    "signature": s.signature,
                }
                for s in self._state.symbols
            ],
        }
        self._index_file.write_text(json.dumps(data), encoding="utf-8")

    def index(self, force: bool = False) -> dict[str, Any]:
        """Index the project, incrementally if possible.

        Args:
            force: Force full re-index

        Returns:
            Index statistics
        """
        stats = {
            "files_indexed": 0,
            "files_skipped": 0,
            "files_removed": 0,
            "symbols_extracted": 0,
            "duration_ms": 0,
        }

        start = time.time()

        if not self.project_root.exists():
            return stats

        # Remove files that no longer exist
        current_files = set()
        for file_path in self.project_root.rglob("*"):
            if file_path.is_file() and not self._should_ignore(file_path):
                rel_path = str(file_path.relative_to(self.project_root))
                current_files.add(rel_path)

        # Remove deleted files from index
        for path in list(self._state.files.keys()):
            if path not in current_files:
                del self._state.files[path]
                self._state.symbols = [s for s in self._state.symbols if s.file_path != path]
                stats["files_removed"] += 1

        # Index or re-index files
        for file_path in self.project_root.rglob("*"):
            if not file_path.is_file():
                continue
            if self._should_ignore(file_path):
                continue

            try:
                rel_path = str(file_path.relative_to(self.project_root))
                current_hash = self._sha256(file_path)
                current_size = file_path.stat().st_size

                # Skip if file hasn't changed
                if not force and rel_path in self._state.files:
                    existing = self._state.files[rel_path]
                    if existing.sha256 == current_hash:
                        stats["files_skipped"] += 1
                        continue

                # Read and index file
                content = file_path.read_text(encoding="utf-8", errors="ignore")
                language = self._detect_language(file_path)

                # Extract symbols
                symbols = self._extract_symbols(file_path, content, language)

                # Update index
                self._state.files[rel_path] = IndexedFile(
                    path=rel_path,
                    sha256=current_hash,
                    indexed_at=time.time(),
                    size=current_size,
                    language=language,
                )

                # Remove old symbols for this file
                self._state.symbols = [s for s in self._state.symbols if s.file_path != rel_path]
                self._state.symbols.extend(symbols)

                stats["files_indexed"] += 1
                stats["symbols_extracted"] += len(symbols)

            except Exception:
                continue

        self._state.last_indexed = time.time()
        self._save()

        stats["duration_ms"] = int((time.time() - start) * 1000)
        return stats

    def search_text(self, query: str, max_results: int = 100) -> list[dict[str, Any]]:
        """Search for text across indexed files.

        Args:
            query: Search query
            max_results: Maximum results to return

        Returns:
            List of matches with file path, line, and context
        """
        results = []
        query_lower = query.lower()

        for rel_path, _file_info in self._state.files.items():
            file_path = self.project_root / rel_path
            if not file_path.exists():
                continue

            try:
                content = file_path.read_text(encoding="utf-8", errors="ignore")
                lines = content.splitlines()

                for line_num, line in enumerate(lines, 1):
                    if query_lower in line.lower():
                        results.append({
                            "path": rel_path,
                            "line": line_num,
                            "text": line.strip()[:200],
                        })
                        if len(results) >= max_results:
                            return results
            except Exception:
                continue

        return results

    def search_symbols(self, query: str, max_results: int = 50) -> list[Symbol]:
        """Search for symbols by name.

        Args:
            query: Symbol name or partial name
            max_results: Maximum results to return

        Returns:
            List of matching symbols
        """
        query_lower = query.lower()
        matches = []

        for symbol in self._state.symbols:
            if query_lower in symbol.name.lower():
                matches.append(symbol)
                if len(matches) >= max_results:
                    break

        return matches

    def get_symbols_in_file(self, file_path: str) -> list[Symbol]:
        """Get all symbols in a specific file.

        Args:
            file_path: Relative path to file

        Returns:
            List of symbols in the file
        """
        return [s for s in self._state.symbols if s.file_path == file_path]

    def add_ignore_pattern(self, pattern: str) -> None:
        """Add a pattern to ignore during indexing."""
        if pattern not in self._ignore_patterns:
            self._ignore_patterns.append(pattern)

    def remove_ignore_pattern(self, pattern: str) -> None:
        """Remove an ignore pattern."""
        if pattern in self._ignore_patterns:
            self._ignore_patterns.remove(pattern)

    def clear(self) -> None:
        """Clear the index."""
        self._state = IndexState(project_root=str(self.project_root))
        if self._index_file.exists():
            self._index_file.unlink()
