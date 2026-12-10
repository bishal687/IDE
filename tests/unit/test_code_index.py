"""Tests for the incremental code index."""
from pathlib import Path

from aura.core.code_index import CodeIndex, IndexedFile, Symbol


def test_index_python_file(tmp_path):
    """Test indexing a Python file."""
    project_dir = tmp_path / "project"
    project_dir.mkdir()

    # Create a Python file
    py_file = project_dir / "main.py"
    py_file.write_text("""
def hello():
    print("hello")

class MyClass:
    def method(self):
        pass
""")

    index = CodeIndex(project_dir, data_dir=tmp_path)
    stats = index.index()

    assert stats["files_indexed"] == 1
    assert stats["symbols_extracted"] > 0

    # Check symbols
    symbols = index.search_symbols("hello")
    assert len(symbols) > 0
    assert symbols[0].name == "hello"
    assert symbols[0].kind == "function"


def test_index_incremental(tmp_path):
    """Test that unchanged files are skipped during incremental indexing."""
    project_dir = tmp_path / "project"
    project_dir.mkdir()

    py_file = project_dir / "main.py"
    py_file.write_text("def hello(): pass")

    index = CodeIndex(project_dir, data_dir=tmp_path)
    stats1 = index.index()
    assert stats1["files_indexed"] == 1

    # Index again without changes
    stats2 = index.index()
    assert stats2["files_indexed"] == 0
    assert stats2["files_skipped"] == 1


def test_index_force_reindex(tmp_path):
    """Test force re-indexing."""
    project_dir = tmp_path / "project"
    project_dir.mkdir()

    py_file = project_dir / "main.py"
    py_file.write_text("def hello(): pass")

    index = CodeIndex(project_dir, data_dir=tmp_path)
    stats1 = index.index()
    assert stats1["files_indexed"] == 1

    # Force re-index
    stats2 = index.index(force=True)
    assert stats2["files_indexed"] == 1


def test_search_text(tmp_path):
    """Test text search across indexed files."""
    project_dir = tmp_path / "project"
    project_dir.mkdir()

    py_file = project_dir / "main.py"
    py_file.write_text("""
def hello():
    print("hello world")
""")

    index = CodeIndex(project_dir, data_dir=tmp_path)
    index.index()

    results = index.search_text("hello")
    assert len(results) > 0
    assert "hello" in results[0]["text"].lower()


def test_search_symbols(tmp_path):
    """Test symbol search."""
    project_dir = tmp_path / "project"
    project_dir.mkdir()

    py_file = project_dir / "main.py"
    py_file.write_text("""
def hello():
    pass

class MyClass:
    pass
""")

    index = CodeIndex(project_dir, data_dir=tmp_path)
    index.index()

    symbols = index.search_symbols("MyClass")
    assert len(symbols) > 0
    assert symbols[0].name == "MyClass"
    assert symbols[0].kind == "class"


def test_get_symbols_in_file(tmp_path):
    """Test getting symbols for a specific file."""
    project_dir = tmp_path / "project"
    project_dir.mkdir()

    py_file = project_dir / "main.py"
    py_file.write_text("def func1(): pass\ndef func2(): pass")

    index = CodeIndex(project_dir, data_dir=tmp_path)
    index.index()

    symbols = index.get_symbols_in_file("main.py")
    assert len(symbols) >= 2


def test_ignore_patterns(tmp_path):
    """Test that ignored files are not indexed."""
    project_dir = tmp_path / "project"
    project_dir.mkdir()

    # Create files that should be ignored
    (project_dir / "__pycache__").mkdir()
    (project_dir / "__pycache__" / "cache.py").write_text("def ignored(): pass")
    (project_dir / "node_modules").mkdir()
    (project_dir / "node_modules" / "module.js").write_text("const x = 1")

    # Create a file that should be indexed
    (project_dir / "main.py").write_text("def hello(): pass")

    index = CodeIndex(project_dir, data_dir=tmp_path)
    stats = index.index()

    assert stats["files_indexed"] == 1


def test_add_ignore_pattern(tmp_path):
    """Test adding custom ignore patterns."""
    project_dir = tmp_path / "project"
    project_dir.mkdir()

    (project_dir / "test.py").write_text("def hello(): pass")
    (project_dir / "build").mkdir()
    (project_dir / "build" / "output.py").write_text("def ignored(): pass")

    index = CodeIndex(project_dir, data_dir=tmp_path)
    index.add_ignore_pattern("build")
    stats = index.index()

    assert stats["files_indexed"] == 1


def test_removed_files(tmp_path):
    """Test that deleted files are removed from index."""
    project_dir = tmp_path / "project"
    project_dir.mkdir()

    py_file = project_dir / "main.py"
    py_file.write_text("def hello(): pass")

    index = CodeIndex(project_dir, data_dir=tmp_path)
    index.index()

    assert len(index._state.files) == 1

    # Delete the file
    py_file.unlink()

    # Re-index
    stats = index.index()
    assert stats["files_removed"] == 1
    assert len(index._state.files) == 0


def test_clear_index(tmp_path):
    """Test clearing the index."""
    project_dir = tmp_path / "project"
    project_dir.mkdir()

    py_file = project_dir / "main.py"
    py_file.write_text("def hello(): pass")

    index = CodeIndex(project_dir, data_dir=tmp_path)
    index.index()

    assert len(index._state.files) > 0

    index.clear()
    assert len(index._state.files) == 0
    assert len(index._state.symbols) == 0


def test_detect_language(tmp_path):
    """Test language detection."""
    project_dir = tmp_path / "project"
    project_dir.mkdir()

    index = CodeIndex(project_dir, data_dir=tmp_path)

    (project_dir / "test.py").write_text("")
    assert index._detect_language(project_dir / "test.py") == "python"

    (project_dir / "test.js").write_text("")
    assert index._detect_language(project_dir / "test.js") == "javascript"

    (project_dir / "test.ts").write_text("")
    assert index._detect_language(project_dir / "test.ts") == "typescript"


def test_persistence(tmp_path):
    """Test that index persists across sessions."""
    project_dir = tmp_path / "project"
    project_dir.mkdir()

    py_file = project_dir / "main.py"
    py_file.write_text("def hello(): pass")

    # Create index
    index1 = CodeIndex(project_dir, data_dir=tmp_path)
    index1.index()
    assert len(index1._state.files) == 1

    # Create new index instance
    index2 = CodeIndex(project_dir, data_dir=tmp_path)
    assert len(index2._state.files) == 1
