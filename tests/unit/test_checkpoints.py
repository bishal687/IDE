"""Tests for the checkpoint and rollback system."""
import json
from pathlib import Path

from aura.storage.checkpoints import Checkpoint, CheckpointFile, CheckpointManager


def test_checkpoint_create_and_get(tmp_path):
    """Test creating and retrieving a checkpoint."""
    manager = CheckpointManager(data_dir=tmp_path)

    # Create test files
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    file1 = project_dir / "test1.txt"
    file1.write_text("content1")
    file2 = project_dir / "test2.txt"
    file2.write_text("content2")

    # Create checkpoint
    checkpoint_id = manager.create(
        label="Test checkpoint",
        project_root=project_dir,
        files=[file1, file2],
    )

    assert checkpoint_id is not None

    # Retrieve checkpoint
    checkpoint = manager.get(checkpoint_id)
    assert checkpoint is not None
    assert checkpoint.label == "Test checkpoint"
    assert checkpoint.project_root == str(project_dir.resolve())
    assert len(checkpoint.files) == 2

    # Check file metadata
    file1_meta = next((f for f in checkpoint.files if f.path == "test1.txt"), None)
    assert file1_meta is not None
    assert file1_meta.existed is True
    assert file1_meta.sha256


def test_checkpoint_list(tmp_path):
    """Test listing checkpoints for a project."""
    manager = CheckpointManager(data_dir=tmp_path)

    project_dir = tmp_path / "project"
    project_dir.mkdir()
    file1 = project_dir / "test.txt"
    file1.write_text("content")

    # Create multiple checkpoints
    id1 = manager.create("Checkpoint 1", project_dir, [file1])
    id2 = manager.create("Checkpoint 2", project_dir, [file1])
    id3 = manager.create("Checkpoint 3", project_dir, [file1])

    # List checkpoints
    checkpoints = manager.list(project_dir)
    assert len(checkpoints) == 3

    # Should be sorted newest first
    assert checkpoints[0].id == id3
    assert checkpoints[1].id == id2
    assert checkpoints[2].id == id1


def test_checkpoint_restore_file(tmp_path):
    """Test restoring a single file from a checkpoint."""
    manager = CheckpointManager(data_dir=tmp_path)

    project_dir = tmp_path / "project"
    project_dir.mkdir()
    file1 = project_dir / "test.txt"
    file1.write_text("original content")

    # Create checkpoint
    checkpoint_id = manager.create("Test", project_dir, [file1])

    # Modify file
    file1.write_text("modified content")

    # Restore file
    success = manager.restore_file(checkpoint_id, file1)
    assert success is True
    assert file1.read_text() == "original content"


def test_checkpoint_restore_nonexistent_file(tmp_path):
    """Test restoring a file that didn't exist in the checkpoint."""
    manager = CheckpointManager(data_dir=tmp_path)

    project_dir = tmp_path / "project"
    project_dir.mkdir()
    file1 = project_dir / "test.txt"
    file1.write_text("content")

    # Create checkpoint without file2
    checkpoint_id = manager.create("Test", project_dir, [file1])

    # Try to restore file2
    file2 = project_dir / "test2.txt"
    success = manager.restore_file(checkpoint_id, file2)
    assert success is False


def test_checkpoint_restore_delete_file(tmp_path):
    """Test that restoring a file that didn't exist deletes it."""
    manager = CheckpointManager(data_dir=tmp_path)

    project_dir = tmp_path / "project"
    project_dir.mkdir()

    # Create checkpoint with no files
    checkpoint_id = manager.create("Test", project_dir, [])

    # Create a file
    file1 = project_dir / "test.txt"
    file1.write_text("content")

    # This won't restore because the file wasn't in the checkpoint
    # For this test, we need to add the file to the checkpoint first
    file1.unlink()
    checkpoint_id = manager.create("Test 2", project_dir, [file1])

    # Create the file again
    file1.write_text("new content")

    # Restore - should delete the file since it didn't exist in checkpoint
    success = manager.restore_file(checkpoint_id, file1)
    assert success is True
    assert file1.exists() is False


def test_checkpoint_restore_all(tmp_path):
    """Test restoring all files from a checkpoint."""
    manager = CheckpointManager(data_dir=tmp_path)

    project_dir = tmp_path / "project"
    project_dir.mkdir()
    file1 = project_dir / "test1.txt"
    file1.write_text("content1")
    file2 = project_dir / "test2.txt"
    file2.write_text("content2")

    # Create checkpoint
    checkpoint_id = manager.create("Test", project_dir, [file1, file2])

    # Modify both files
    file1.write_text("modified1")
    file2.write_text("modified2")

    # Restore all
    success = manager.restore_all(checkpoint_id)
    assert success is True
    assert file1.read_text() == "content1"
    assert file2.read_text() == "content2"


def test_checkpoint_diff_against(tmp_path):
    """Test getting diff between checkpoint and current file."""
    manager = CheckpointManager(data_dir=tmp_path)

    project_dir = tmp_path / "project"
    project_dir.mkdir()
    file1 = project_dir / "test.txt"
    file1.write_text("original")

    # Create checkpoint
    checkpoint_id = manager.create("Test", project_dir, [file1])

    # Modify file
    file1.write_text("modified")

    # Get diff
    old_content, new_content = manager.diff_against(checkpoint_id, file1)
    assert old_content == "original"
    assert new_content == "modified"


def test_checkpoint_delete(tmp_path):
    """Test deleting a checkpoint."""
    manager = CheckpointManager(data_dir=tmp_path)

    project_dir = tmp_path / "project"
    project_dir.mkdir()
    file1 = project_dir / "test.txt"
    file1.write_text("content")

    # Create checkpoint
    checkpoint_id = manager.create("Test", project_dir, [file1])

    # Verify it exists
    assert manager.get(checkpoint_id) is not None

    # Delete it
    success = manager.delete(checkpoint_id)
    assert success is True

    # Verify it's gone
    assert manager.get(checkpoint_id) is None


def test_checkpoint_cleanup_old(tmp_path):
    """Test cleaning up old checkpoints beyond max_count."""
    manager = CheckpointManager(data_dir=tmp_path)

    project_dir = tmp_path / "project"
    project_dir.mkdir()
    file1 = project_dir / "test.txt"
    file1.write_text("content")

    # Create 5 checkpoints
    for i in range(5):
        manager.create(f"Checkpoint {i}", project_dir, [file1])

    # Cleanup to keep only 3
    deleted = manager.cleanup_old(project_dir, max_count=3)
    assert deleted == 2

    # Verify only 3 remain
    checkpoints = manager.list(project_dir)
    assert len(checkpoints) == 3


def test_checkpoint_file_permissions(tmp_path):
    """Test that file permissions are preserved."""
    manager = CheckpointManager(data_dir=tmp_path)

    project_dir = tmp_path / "project"
    project_dir.mkdir()
    file1 = project_dir / "test.txt"
    file1.write_text("content")
    original_mode = file1.stat().st_mode

    # Create checkpoint
    checkpoint_id = manager.create("Test", project_dir, [file1])

    # Modify file
    file1.write_text("modified")

    # Restore
    manager.restore_file(checkpoint_id, file1)

    # Check permissions
    restored_mode = file1.stat().st_mode
    assert restored_mode == original_mode
