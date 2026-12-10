"""Local project scan and memory.

The scan is deterministic and local. It never uploads files. It skips build
folders, binary files, secret files and files larger than 300 KB. Facts are
stored in the existing SQLite database with their source path.
"""
from __future__ import annotations

import fnmatch
import json
import os
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from aura.tools.agent_tools import IGNORE_DIRS

MAX_FILE_BYTES = 300_000
MAX_FILES = 2500
SECRET_NAMES = {
    ".env",
    ".env.local",
    ".env.development",
    ".env.production",
    ".npmrc",
    ".pypirc",
    ".netrc",
    "credentials",
    "credentials.json",
    "id_rsa",
    "id_ed25519",
    "secrets.json",
    "secrets.yaml",
    "secrets.yml",
}
SECRET_SUFFIXES = (".pem", ".key", ".pfx", ".p12", ".keystore")
BINARY_SUFFIXES = {
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".pdf", ".zip", ".gz",
    ".7z", ".exe", ".dll", ".so", ".dylib", ".pyc", ".woff", ".woff2", ".ttf",
    ".mp4", ".mp3", ".wav", ".sqlite", ".db",
}
LANGUAGE_BY_SUFFIX = {
    ".py": "Python", ".ts": "TypeScript", ".tsx": "TypeScript", ".js": "JavaScript",
    ".jsx": "JavaScript", ".rs": "Rust", ".go": "Go", ".java": "Java", ".php": "PHP",
    ".cs": "C#", ".rb": "Ruby", ".css": "CSS", ".html": "HTML", ".md": "Markdown",
    ".json": "JSON", ".yaml": "YAML", ".yml": "YAML", ".toml": "TOML", ".sh": "Shell",
}
MANIFESTS = ("pyproject.toml", "package.json", "Cargo.toml", "go.mod", "pom.xml",
             "requirements.txt", "composer.json", "Gemfile")


@dataclass
class ProjectFact:
    kind: str
    content: str
    source: str


@dataclass
class ScanResult:
    root: str
    file_count: int = 0
    languages: dict[str, int] = field(default_factory=dict)
    facts: list[ProjectFact] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)


def _gitignore_patterns(root: Path) -> list[str]:
    path = root / ".gitignore"
    if not path.is_file():
        return []
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except Exception:
        return []
    return [ln.strip() for ln in lines if ln.strip() and not ln.startswith("#") and not ln.startswith("!")]


def _ignored(rel: str, name: str, patterns: list[str]) -> bool:
    for pattern in patterns:
        clean = pattern.rstrip("/")
        if fnmatch.fnmatch(rel, pattern) or fnmatch.fnmatch(name, pattern):
            return True
        if fnmatch.fnmatch(rel, clean + "/*"):
            return True
    return False


def _is_secret(name: str) -> bool:
    lowered = name.lower()
    return lowered in SECRET_NAMES or lowered.startswith(".env.") or lowered.endswith(SECRET_SUFFIXES)


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except Exception:
        return ""


def _manifest_facts(root: Path) -> list[ProjectFact]:
    facts: list[ProjectFact] = []
    pyproject = root / "pyproject.toml"
    if pyproject.is_file():
        text = _read_text(pyproject)
        name = re.search(r'^name\s*=\s*"([^"]+)"', text, re.MULTILINE)
        if name:
            facts.append(ProjectFact("dependency", f"Python package: {name.group(1)}", "pyproject.toml"))
        for dep in re.findall(r'^"([A-Za-z0-9_.\-]+)\s*[<>=]', text, re.MULTILINE)[:12]:
            facts.append(ProjectFact("dependency", f"Python dependency: {dep}", "pyproject.toml"))
        if "pytest" in text:
            facts.append(ProjectFact("command", "Tests: python -m pytest", "pyproject.toml"))
        if "ruff" in text:
            facts.append(ProjectFact("command", "Lint: python -m ruff check .", "pyproject.toml"))
    package = root / "package.json"
    if package.is_file():
        try:
            data = json.loads(_read_text(package) or "{}")
        except Exception:
            data = {}
        if data.get("name"):
            facts.append(ProjectFact("dependency", f"Node package: {data['name']}", "package.json"))
        scripts = data.get("scripts") or {}
        for key in ("dev", "build", "test", "lint", "typecheck"):
            if key in scripts:
                facts.append(ProjectFact("command", f"npm run {key}: {scripts[key]}", "package.json"))
        deps = list((data.get("dependencies") or {}).keys())[:12]
        for dep in deps:
            facts.append(ProjectFact("dependency", f"Node dependency: {dep}", "package.json"))
    cargo = root / "Cargo.toml"
    if cargo.is_file():
        facts.append(ProjectFact("dependency", "Rust Cargo project", "Cargo.toml"))
    return facts


def _readme_fact(root: Path) -> list[ProjectFact]:
    for name in ("README.md", "README.rst", "README.txt"):
        path = root / name
        if path.is_file():
            for line in _read_text(path).splitlines():
                clean = line.strip().lstrip("#").strip()
                if clean:
                    return [ProjectFact("architecture", clean[:200], name)]
    return []


def scan_project(root: str | Path, max_files: int = MAX_FILES) -> ScanResult:
    base = Path(root).resolve()
    result = ScanResult(root=str(base))
    if not base.is_dir():
        return result
    patterns = _gitignore_patterns(base)
    languages: Counter[str] = Counter()
    dirs: Counter[str] = Counter()
    scanned = 0

    for dirpath, dirnames, filenames in os.walk(base):
        current = Path(dirpath)
        rel_dir = current.relative_to(base).as_posix()
        rel_dir = "" if rel_dir == "." else rel_dir
        dirnames[:] = sorted(
            d for d in dirnames
            if d not in IGNORE_DIRS
            and not _ignored(f"{rel_dir}/{d}".lstrip("/"), d, patterns)
        )
        for name in sorted(filenames):
            path = current / name
            rel = path.relative_to(base).as_posix()
            if _ignored(rel, name, patterns):
                continue
            if _is_secret(name) or path.suffix.lower() in BINARY_SUFFIXES:
                result.skipped.append(rel)
                continue
            try:
                if path.stat().st_size > MAX_FILE_BYTES:
                    result.skipped.append(rel)
                    continue
            except OSError:
                continue
            scanned += 1
            if scanned > max_files:
                break
            language = LANGUAGE_BY_SUFFIX.get(path.suffix.lower())
            if language:
                languages[language] += 1
            if rel_dir:
                dirs[rel_dir.split("/")[0]] += 1
        if scanned > max_files:
            break

    result.file_count = scanned
    result.languages = dict(languages.most_common())
    for language, count in languages.most_common(6):
        result.facts.append(ProjectFact("language", f"{language}: {count} files", "scan"))
    for name, count in dirs.most_common(8):
        result.facts.append(ProjectFact("structure", f"{name}/: {count} files", "scan"))
    result.facts.extend(_manifest_facts(base))
    result.facts.extend(_readme_fact(base))
    return result


def rank_facts(facts: list[ProjectFact], query: str, limit: int = 8) -> list[ProjectFact]:
    tokens = [t for t in re.split(r"[^a-z0-9]+", query.lower()) if len(t) > 2]
    if not tokens:
        return facts[:limit]

    def score(fact: ProjectFact) -> int:
        text = f"{fact.kind} {fact.content} {fact.source}".lower()
        return sum(1 for token in tokens if token in text)

    ranked = sorted(facts, key=score, reverse=True)
    selected = [f for f in ranked if score(f) > 0]
    return (selected or ranked)[:limit]


class ProjectMemoryService:
    """Stores scan facts for the open project and builds prompt context."""

    def __init__(self, storage) -> None:
        self.storage = storage
        self._last = ScanResult(root="")

    def refresh(self, root: str | Path) -> ScanResult:
        result = scan_project(root)
        self._last = result
        if str(root) and self.storage is not None:
            self.storage.replace_project_memory(result.root, result.facts)
        return result

    def facts(self, root: str | Path) -> list[ProjectFact]:
        if self.storage is None:
            return self._last.facts
        rows = self.storage.project_memory(str(Path(root).resolve()))
        return [ProjectFact(kind=r.kind, content=r.content, source=r.source) for r in rows]

    def context_for(self, root: str | Path | None, query: str = "", limit: int = 8) -> str:
        if root is None:
            return ""
        facts = rank_facts(self.facts(root), query, limit)
        if not facts:
            return ""
        lines = [f"- [{f.kind}] {f.content} ({f.source})" for f in facts]
        return "\n".join(lines)
