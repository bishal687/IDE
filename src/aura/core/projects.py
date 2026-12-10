"""Multi-project registry and management.

Allows the IDE to work with multiple projects simultaneously, with
per-project settings, trust levels, and instructions.
"""
from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from platformdirs import user_data_dir

APP_NAME = "AURA_IDE"
APP_AUTHOR = "AURA"


@dataclass
class Project:
    """Represents a registered project."""

    id: str
    name: str
    root: str
    is_git: bool = False
    languages: list[str] = field(default_factory=list)
    last_opened: float = 0.0
    is_trusted: bool = False
    instructions: str = ""
    exclusions: list[str] = field(default_factory=list)
    created_at: float = 0.0


class ProjectRegistry:
    """Registry for managing multiple projects.

    Projects are stored in a JSON file in the data directory.
    """

    def __init__(self, data_dir: Path | None = None) -> None:
        if data_dir is None:
            data_dir = Path(user_data_dir(APP_NAME, APP_AUTHOR))
        self._data_dir = data_dir
        self._data_dir.mkdir(parents=True, exist_ok=True)
        self._projects_file = self._data_dir / "projects.json"
        self._projects: dict[str, Project] = {}
        self._load()

    def _load(self) -> None:
        """Load projects from disk."""
        if not self._projects_file.exists():
            return

        try:
            data = json.loads(self._projects_file.read_text(encoding="utf-8"))
            for project_data in data.get("projects", []):
                project = Project(**project_data)
                self._projects[project.id] = project
        except Exception:
            # If the file is corrupted, start fresh
            self._projects = {}

    def _save(self) -> None:
        """Save projects to disk."""
        data = {
            "projects": [
                {
                    "id": p.id,
                    "name": p.name,
                    "root": p.root,
                    "is_git": p.is_git,
                    "languages": p.languages,
                    "last_opened": p.last_opened,
                    "is_trusted": p.is_trusted,
                    "instructions": p.instructions,
                    "exclusions": p.exclusions,
                    "created_at": p.created_at,
                }
                for p in self._projects.values()
            ]
        }
        self._projects_file.write_text(json.dumps(data, indent=2), encoding="utf-8")

    def register(
        self,
        root: Path,
        name: str | None = None,
        instructions: str = "",
        exclusions: list[str] | None = None,
    ) -> Project:
        """Register a new project.

        Args:
            root: Path to the project root
            name: Optional project name (defaults to folder name)
            instructions: Project-specific instructions for the AI
            exclusions: List of glob patterns to exclude from AI context

        Returns:
            The registered Project
        """
        root = Path(root).resolve()
        project_id = str(uuid.uuid4())

        # Check if already registered
        for project in self._projects.values():
            if Path(project.root).resolve() == root:
                # Update existing project
                project.last_opened = datetime.now().timestamp()
                if name:
                    project.name = name
                if instructions:
                    project.instructions = instructions
                if exclusions is not None:
                    project.exclusions = exclusions
                self._save()
                return project

        # Create new project
        if name is None:
            name = root.name

        # Detect if it's a git repo
        is_git = (root / ".git").exists()

        # Detect languages (simple heuristic)
        languages = self._detect_languages(root)

        project = Project(
            id=project_id,
            name=name,
            root=str(root),
            is_git=is_git,
            languages=languages,
            last_opened=datetime.now().timestamp(),
            created_at=datetime.now().timestamp(),
            instructions=instructions,
            exclusions=exclusions or [],
        )

        self._projects[project_id] = project
        self._save()
        return project

    def _detect_languages(self, root: Path) -> list[str]:
        """Detect programming languages in the project."""
        language_indicators = {
            "Python": [".py", "pyproject.toml", "requirements.txt", "setup.py"],
            "JavaScript": [".js", ".jsx", "package.json", "yarn.lock"],
            "TypeScript": [".ts", ".tsx", "tsconfig.json"],
            "Rust": [".rs", "Cargo.toml"],
            "Go": [".go", "go.mod"],
            "Java": [".java", "pom.xml", "build.gradle"],
            "C#": [".cs", ".csproj"],
            "C++": [".cpp", ".cc", ".cxx", "CMakeLists.txt"],
            "Ruby": [".rb", "Gemfile"],
            "PHP": [".php", "composer.json"],
        }

        detected = set()
        if not root.exists():
            return list(detected)

        try:
            for lang, indicators in language_indicators.items():
                for indicator in indicators:
                    # Check for files with extension
                    if indicator.startswith("."):
                        if any(root.rglob(f"*{indicator}")):
                            detected.add(lang)
                            break
                    # Check for specific files
                    else:
                        if (root / indicator).exists():
                            detected.add(lang)
                            break
        except Exception:
            pass

        return sorted(detected)

    def get(self, project_id: str) -> Project | None:
        """Get a project by ID."""
        return self._projects.get(project_id)

    def get_by_root(self, root: Path) -> Project | None:
        """Get a project by its root path."""
        root = Path(root).resolve()
        for project in self._projects.values():
            if Path(project.root).resolve() == root:
                return project
        return None

    def list_all(self) -> list[Project]:
        """List all registered projects, sorted by last opened."""
        projects = list(self._projects.values())
        projects.sort(key=lambda p: p.last_opened, reverse=True)
        return projects

    def update(self, project_id: str, **kwargs) -> bool:
        """Update project properties.

        Args:
            project_id: Project ID
            **kwargs: Properties to update (name, instructions, exclusions, is_trusted)

        Returns:
            True if updated, False if project not found
        """
        project = self._projects.get(project_id)
        if project is None:
            return False

        for key, value in kwargs.items():
            if hasattr(project, key):
                setattr(project, key, value)

        self._save()
        return True

    def set_trusted(self, project_id: str, trusted: bool) -> bool:
        """Set the trust status of a project."""
        return self.update(project_id, is_trusted=trusted)

    def is_trusted(self, project_id: str) -> bool:
        """Check if a project is trusted."""
        project = self._projects.get(project_id)
        return project.is_trusted if project else False

    def mark_opened(self, project_id: str) -> None:
        """Mark a project as opened (updates last_opened timestamp)."""
        project = self._projects.get(project_id)
        if project:
            project.last_opened = datetime.now().timestamp()
            self._save()

    def remove(self, project_id: str) -> bool:
        """Remove a project from the registry.

        Args:
            project_id: Project ID

        Returns:
            True if removed, False if not found
        """
        if project_id in self._projects:
            del self._projects[project_id]
            self._save()
            return True
        return False

    def get_exclusions(self, project_id: str) -> list[str]:
        """Get exclusion patterns for a project."""
        project = self._projects.get(project_id)
        return project.exclusions if project else []

    def get_instructions(self, project_id: str) -> str:
        """Get project-specific instructions."""
        project = self._projects.get(project_id)
        return project.instructions if project else ""
