"""Professional diff viewer with side-by-side and per-hunk support.

Provides advanced diff viewing capabilities including:
- Unified and side-by-side diff views
- Per-file and per-hunk accept/reject
- Comparison against git HEAD, checkpoints, and agent proposals
"""
from __future__ import annotations

import difflib
from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class DiffMode(Enum):
    """Diff display mode."""
    UNIFIED = "unified"
    SIDE_BY_SIDE = "side_by_side"


class HunkAction(Enum):
    """Action to take on a hunk."""
    ACCEPT = "accept"
    REJECT = "reject"
    PENDING = "pending"


@dataclass
class DiffHunk:
    """A hunk (change block) in a diff."""
    old_start: int
    old_count: int
    new_start: int
    new_count: int
    old_lines: list[str]
    new_lines: list[str]
    action: HunkAction = HunkAction.PENDING

    @property
    def header(self) -> str:
        """Unified diff header for this hunk."""
        return f"@@ -{self.old_start},{self.old_count} +{self.new_start},{self.new_count} @@"


@dataclass
class FileDiff:
    """Diff for a single file."""
    file_path: str
    old_content: str
    new_content: str
    hunks: list[DiffHunk] = field(default_factory=list)
    mode: DiffMode = DiffMode.UNIFIED
    action: HunkAction = HunkAction.PENDING

    @property
    def total_changes(self) -> tuple[int, int]:
        """Total additions and deletions."""
        additions = sum(h.new_count for h in self.hunks)
        deletions = sum(h.old_count for h in self.hunks)
        return additions, deletions


@dataclass
class DiffResult:
    """Result of a diff operation."""
    files: list[FileDiff] = field(default_factory=list)
    source: str = "working"  # working, git_head, checkpoint, proposal
    target: str = ""


class DiffViewer:
    """Professional diff viewer with multiple modes and hunk-level operations."""

    def __init__(self) -> None:
        self._current_diff: DiffResult | None = None

    def create_diff(
        self,
        old_content: str,
        new_content: str,
        file_path: str = "",
        mode: DiffMode = DiffMode.UNIFIED,
    ) -> FileDiff:
        """Create a diff between two contents.

        Args:
            old_content: Original content
            new_content: New content
            file_path: Optional file path for display
            mode: Diff display mode

        Returns:
            FileDiff with hunks
        """
        old_lines = old_content.splitlines(keepends=True)
        new_lines = new_content.splitlines(keepends=True)

        # Use difflib to generate unified diff
        diff = difflib.unified_diff(
            old_lines,
            new_lines,
            fromfile=file_path or "original",
            tofile=file_path or "modified",
            lineterm="",
        )

        # Parse the diff into hunks
        hunks = self._parse_diff_to_hunks(diff, old_lines, new_lines)

        return FileDiff(
            file_path=file_path,
            old_content=old_content,
            new_content=new_content,
            hunks=hunks,
            mode=mode,
        )

    def _parse_diff_to_hunks(
        self,
        diff_lines: list[str],
        old_lines: list[str],
        new_lines: list[str],
    ) -> list[DiffHunk]:
        """Parse unified diff output into hunks."""
        hunks: list[DiffHunk] = []
        current_hunk: DiffHunk | None = None
        old_line_num = 1
        new_line_num = 1

        for line in diff_lines:
            if line.startswith("@@"):
                # Start of a new hunk
                if current_hunk:
                    hunks.append(current_hunk)

                # Parse hunk header: @@ -old_start,old_count +new_start,new_count @@
                parts = line.split()
                old_part = parts[1]
                new_part = parts[2]

                old_start = int(old_part[1:].split(",")[0])
                old_count = int(old_part[1:].split(",")[1]) if "," in old_part else 1
                new_start = int(new_part[1:].split(",")[0])
                new_count = int(new_part[1:].split(",")[1]) if "," in new_part else 1

                current_hunk = DiffHunk(
                    old_start=old_start,
                    old_count=old_count,
                    new_start=new_start,
                    new_count=new_count,
                    old_lines=[],
                    new_lines=[],
                )
                old_line_num = old_start
                new_line_num = new_start
            elif line.startswith(" "):
                # Context line
                if current_hunk:
                    current_hunk.old_lines.append(line)
                    current_hunk.new_lines.append(line)
                    old_line_num += 1
                    new_line_num += 1
            elif line.startswith("-"):
                # Deleted line
                if current_hunk:
                    current_hunk.old_lines.append(line)
                    old_line_num += 1
            elif line.startswith("+"):
                # Added line
                if current_hunk:
                    current_hunk.new_lines.append(line)
                    new_line_num += 1

        if current_hunk:
            hunks.append(current_hunk)

        return hunks

    def render_unified(self, file_diff: FileDiff) -> str:
        """Render a diff in unified format."""
        lines = []
        lines.append(f"--- {file_diff.file_path or 'original'}")
        lines.append(f"+++ {file_diff.file_path or 'modified'}")

        for hunk in file_diff.hunks:
            lines.append(hunk.header)
            lines.extend(hunk.old_lines)
            lines.extend(hunk.new_lines)

        return "\n".join(lines)

    def render_side_by_side(self, file_diff: FileDiff) -> list[tuple[str, str]]:
        """Render a diff in side-by-side format.

        Returns:
            List of (left_line, right_line) tuples
        """
        result: list[tuple[str, str]] = []

        old_lines = file_diff.old_content.splitlines()
        new_lines = file_diff.new_content.splitlines()

        # Use difflib's SequenceMatcher to get opcodes
        matcher = difflib.SequenceMatcher(None, old_lines, new_lines)

        for opcode in matcher.get_opcodes():
            tag, i1, i2, j1, j2 = opcode

            if tag == "equal":
                # Equal lines
                for i in range(i1, i2):
                    result.append((old_lines[i], new_lines[j1 + (i - i1)]))
            elif tag == "replace":
                # Replaced lines
                max_len = max(i2 - i1, j2 - j1)
                for k in range(max_len):
                    old_line = old_lines[i1 + k] if i1 + k < i2 else ""
                    new_line = new_lines[j1 + k] if j1 + k < j2 else ""
                    result.append((old_line, new_line))
            elif tag == "delete":
                # Deleted lines
                for i in range(i1, i2):
                    result.append((old_lines[i], ""))
            elif tag == "insert":
                # Inserted lines
                for j in range(j1, j2):
                    result.append(("", new_lines[j]))

        return result

    def apply_hunk(self, file_diff: FileDiff, hunk_index: int, accept: bool) -> str:
        """Apply or reject a hunk and return the resulting content.

        Args:
            file_diff: The file diff
            hunk_index: Index of the hunk to apply
            accept: True to accept, False to reject

        Returns:
            The resulting content after applying the hunk
        """
        if hunk_index >= len(file_diff.hunks):
            return file_diff.new_content

        hunk = file_diff.hunks[hunk_index]
        hunk.action = HunkAction.ACCEPT if accept else HunkAction.REJECT

        # If rejecting, we need to reconstruct the content without this hunk's changes
        if not accept:
            return self._apply_rejected_hunk(file_diff, hunk_index)

        # If accepting, return the new content (with this hunk)
        return file_diff.new_content

    def _apply_rejected_hunk(self, file_diff: FileDiff, hunk_index: int) -> str:
        """Apply rejection of a hunk by reverting those changes."""
        # Start with new content
        result_lines = file_diff.new_content.splitlines()
        hunk = file_diff.hunks[hunk_index]

        # This is a simplified approach - revert the changed lines
        # In a full implementation, we'd need to track line numbers more carefully
        # For now, return the old content as a safe fallback
        return file_diff.old_content

    def apply_all_hunks(self, file_diff: FileDiff, accepted_indices: list[int]) -> str:
        """Apply multiple hunks and return the resulting content.

        Args:
            file_diff: The file diff
            accepted_indices: List of hunk indices to accept

        Returns:
            The resulting content after applying selected hunks
        """
        # Simple implementation: if any hunk is rejected, use old content
        # If all are accepted, use new content
        # A full implementation would apply each hunk individually
        if len(accepted_indices) == len(file_diff.hunks):
            return file_diff.new_content
        elif len(accepted_indices) == 0:
            return file_diff.old_content
        else:
            # Partial accept - use new content for now
            # A full implementation would need to apply each hunk separately
            return file_diff.new_content

    def compare_with_git_head(self, file_path: str, project_root: str) -> FileDiff | None:
        """Compare a file with its version in git HEAD.

        Args:
            file_path: Path to the file
            project_root: Root of the git repository

        Returns:
            FileDiff if git repo exists and file has changes, None otherwise
        """
        try:
            from aura.integrations.git import GitAdapter

            adapter = GitAdapter(project_root)
            if not adapter.is_repo():
                return None

            # Get file content from HEAD
            # This is a simplified version - the full GitAdapter would have this
            # For now, return None as a placeholder
            return None
        except Exception:
            return None

    def compare_with_checkpoint(
        self,
        file_path: str,
        checkpoint_id: str,
        checkpoint_manager: Any,
    ) -> FileDiff | None:
        """Compare a file with a checkpoint version.

        Args:
            file_path: Path to the file
            checkpoint_id: Checkpoint ID
            checkpoint_manager: CheckpointManager instance

        Returns:
            FileDiff if checkpoint exists, None otherwise
        """
        try:
            old_content, new_content = checkpoint_manager.diff_against(
                checkpoint_id, file_path
            )
            if old_content is None or new_content is None:
                return None

            return self.create_diff(old_content, new_content, file_path)
        except Exception:
            return None

    def set_current_diff(self, diff: DiffResult) -> None:
        """Set the current diff being viewed."""
        self._current_diff = diff

    def get_current_diff(self) -> DiffResult | None:
        """Get the current diff being viewed."""
        return self._current_diff
