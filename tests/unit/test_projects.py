"""Tests for the multi-project registry."""
from pathlib import Path

from aura.core.projects import Project, ProjectRegistry


def test_register_project(tmp_path):
    """Test registering a new project."""
    registry = ProjectRegistry(data_dir=tmp_path)

    # Create a test project directory
    project_dir = tmp_path / "test_project"
    project_dir.mkdir()
    (project_dir / "main.py").write_text("print('hello')")

    # Register the project
    project = registry.register(project_dir, name="Test Project")

    assert project.name == "Test Project"
    assert project.root == str(project_dir.resolve())
    assert project.is_git is False
    assert "Python" in project.languages
    assert project.is_trusted is False

    # Verify it was saved
    project_retrieved = registry.get(project.id)
    assert project_retrieved is not None
    assert project_retrieved.name == "Test Project"


def test_register_existing_project(tmp_path):
    """Test that registering an existing project updates it."""
    registry = ProjectRegistry(data_dir=tmp_path)

    project_dir = tmp_path / "test_project"
    project_dir.mkdir()

    # Register initially
    project1 = registry.register(project_dir, name="Project 1")
    assert project1.name == "Project 1"

    # Register again with different name
    project2 = registry.register(project_dir, name="Project 2")
    assert project2.id == project1.id
    assert project2.name == "Project 2"


def test_detect_languages(tmp_path):
    """Test language detection."""
    registry = ProjectRegistry(data_dir=tmp_path)

    # Python project
    python_dir = tmp_path / "python_project"
    python_dir.mkdir()
    (python_dir / "main.py").write_text("print('hello')")
    python_project = registry.register(python_dir)
    assert "Python" in python_project.languages

    # JavaScript project
    js_dir = tmp_path / "js_project"
    js_dir.mkdir()
    (js_dir / "package.json").write_text("{}")
    js_project = registry.register(js_dir)
    assert "JavaScript" in js_project.languages

    # Multiple languages
    mixed_dir = tmp_path / "mixed_project"
    mixed_dir.mkdir()
    (mixed_dir / "app.py").write_text("")
    (mixed_dir / "package.json").write_text("{}")
    mixed_project = registry.register(mixed_dir)
    assert "Python" in mixed_project.languages
    assert "JavaScript" in mixed_project.languages


def test_git_detection(tmp_path):
    """Test git repository detection."""
    registry = ProjectRegistry(data_dir=tmp_path)

    # Non-git project
    project_dir = tmp_path / "regular_project"
    project_dir.mkdir()
    project = registry.register(project_dir)
    assert project.is_git is False

    # Git project
    git_dir = tmp_path / "git_project"
    git_dir.mkdir()
    (git_dir / ".git").mkdir()
    git_project = registry.register(git_dir)
    assert git_project.is_git is True


def test_list_projects(tmp_path):
    """Test listing all projects."""
    registry = ProjectRegistry(data_dir=tmp_path)

    # Register multiple projects
    for i in range(3):
        project_dir = tmp_path / f"project_{i}"
        project_dir.mkdir()
        registry.register(project_dir, name=f"Project {i}")

    projects = registry.list_all()
    assert len(projects) == 3


def test_update_project(tmp_path):
    """Test updating project properties."""
    registry = ProjectRegistry(data_dir=tmp_path)

    project_dir = tmp_path / "test_project"
    project_dir.mkdir()
    project = registry.register(project_dir, name="Test")

    # Update name
    success = registry.update(project.id, name="Updated Name")
    assert success is True

    updated = registry.get(project.id)
    assert updated.name == "Updated Name"

    # Update instructions
    success = registry.update(project.id, instructions="Use Python 3.11")
    assert success is True

    updated = registry.get(project.id)
    assert updated.instructions == "Use Python 3.11"


def test_set_trusted(tmp_path):
    """Test setting project trust status."""
    registry = ProjectRegistry(data_dir=tmp_path)

    project_dir = tmp_path / "test_project"
    project_dir.mkdir()
    project = registry.register(project_dir)

    assert project.is_trusted is False

    # Set as trusted
    success = registry.set_trusted(project.id, trusted=True)
    assert success is True

    updated = registry.get(project.id)
    assert updated.is_trusted is True

    # Set as untrusted
    success = registry.set_trusted(project.id, trusted=False)
    assert success is True

    updated = registry.get(project.id)
    assert updated.is_trusted is False


def test_is_trusted(tmp_path):
    """Test checking project trust status."""
    registry = ProjectRegistry(data_dir=tmp_path)

    project_dir = tmp_path / "test_project"
    project_dir.mkdir()
    project = registry.register(project_dir)

    assert registry.is_trusted(project.id) is False

    registry.set_trusted(project.id, trusted=True)
    assert registry.is_trusted(project.id) is True


def test_mark_opened(tmp_path):
    """Test marking a project as opened."""
    registry = ProjectRegistry(data_dir=tmp_path)

    project_dir = tmp_path / "test_project"
    project_dir.mkdir()
    project = registry.register(project_dir)

    original_timestamp = project.last_opened

    # Mark as opened
    registry.mark_opened(project.id)

    updated = registry.get(project.id)
    assert updated.last_opened > original_timestamp


def test_remove_project(tmp_path):
    """Test removing a project."""
    registry = ProjectRegistry(data_dir=tmp_path)

    project_dir = tmp_path / "test_project"
    project_dir.mkdir()
    project = registry.register(project_dir)

    assert registry.get(project.id) is not None

    # Remove
    success = registry.remove(project.id)
    assert success is True

    assert registry.get(project.id) is None


def test_get_by_root(tmp_path):
    """Test getting a project by its root path."""
    registry = ProjectRegistry(data_dir=tmp_path)

    project_dir = tmp_path / "test_project"
    project_dir.mkdir()
    project = registry.register(project_dir)

    # Get by root
    found = registry.get_by_root(project_dir)
    assert found is not None
    assert found.id == project.id

    # Non-existent project
    not_found = registry.get_by_root(tmp_path / "nonexistent")
    assert not_found is None


def test_exclusions(tmp_path):
    """Test project exclusions."""
    registry = ProjectRegistry(data_dir=tmp_path)

    project_dir = tmp_path / "test_project"
    project_dir.mkdir()
    project = registry.register(project_dir, exclusions=["*.log", "node_modules"])

    exclusions = registry.get_exclusions(project.id)
    assert "*.log" in exclusions
    assert "node_modules" in exclusions


def test_instructions(tmp_path):
    """Test project instructions."""
    registry = ProjectRegistry(data_dir=tmp_path)

    project_dir = tmp_path / "test_project"
    project_dir.mkdir()
    instructions = "Use Python 3.11 and follow PEP 8 style guide."
    project = registry.register(project_dir, instructions=instructions)

    retrieved = registry.get_instructions(project.id)
    assert retrieved == instructions
