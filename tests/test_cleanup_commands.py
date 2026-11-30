"""Exercise the cleanup CLI from outside its owning checkout."""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

import commands


def create_files(root, *names):
    for name in names:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("synthetic fixture")


@pytest.fixture
def checkouts(tmp_path):
    project = tmp_path / "owned"
    caller = tmp_path / "caller"
    project.mkdir()
    caller.mkdir()
    script = project / "commands.py"
    shutil.copyfile(Path(commands.__file__), script)

    def run(command):
        return subprocess.run([sys.executable, str(script), command], cwd=caller, capture_output=True, text=True)

    return project, caller, run


def test_clean_build_only_removes_root_build_directories(checkouts):
    project, caller, run = checkouts
    generated = ("build", "dist", "package.egg-info", "__pycache__")
    create_files(project, *(f"{directory}/artifact" for directory in generated))
    create_files(project, "source.py", "note.egg-info", "nested/source.egg-info/artifact", ".venv/build/artifact")
    create_files(caller, "dist/artifact", "sentinel")
    (project / "linked.egg-info").symlink_to(caller / "dist", target_is_directory=True)

    result = run("clean-build")

    assert result.returncode == 0, result.stderr
    assert all(not (project / directory).exists() for directory in generated)
    assert (caller / "dist/artifact").is_file()
    assert (project / "source.py").is_file()
    assert (project / "note.egg-info").is_file()
    assert (project / "nested/source.egg-info/artifact").is_file()
    assert (project / ".venv/build/artifact").is_file()
    assert (project / "linked.egg-info").is_symlink()


def test_clean_pyc_prunes_environments_and_git_metadata(checkouts):
    project, caller, run = checkouts
    selected = ("root.pyo", "pkg/__pycache__/module.pyc", "pkg/editor.py~")
    preserved = (
        "pkg/editor.py",
        "pkg/directory.pyc/sentinel",
        ".git/hooks/work~",
        ".venv/lib/dependency.pyc",
        ".tox/lib/dependency.pyc",
        "node_modules/pkg/dependency.pyc",
        "custom-env/pyvenv.cfg",
        "custom-env/lib/dependency.pyc",
    )
    create_files(project, *selected, *preserved)
    create_files(caller, "out.pyc")
    (project / "external").symlink_to(caller, target_is_directory=True)
    (project / "external.pyc").symlink_to(caller / "out.pyc")

    result = run("clean-pyc")

    assert result.returncode == 0, result.stderr
    assert all(not (project / name).exists() for name in selected)
    assert all((project / name).is_file() for name in preserved)
    assert (caller / "out.pyc").is_file()
    assert (project / "external.pyc").is_symlink()


@pytest.mark.parametrize(("command", "name"), [("clean-build", "dist"), ("clean-pyc", "cache.pyc")])
def test_cleanup_propagates_deletion_error(tmp_path, monkeypatch, command, name):
    failure = tmp_path / name
    monkeypatch.setattr(commands, "get_project_root", lambda: tmp_path)
    if command == "clean-build":
        failure.mkdir()

        def deny_delete(path):
            raise PermissionError(13, "synthetic permission denied", path)

        monkeypatch.setattr(shutil, "rmtree", deny_delete)
    else:
        failure.touch()
        unlink = Path.unlink

        def deny_selected_path(path, *args, **kwargs):
            if path == failure:
                raise PermissionError(13, "synthetic permission denied", path)
            return unlink(path, *args, **kwargs)

        monkeypatch.setattr(Path, "unlink", deny_selected_path)

    result = CliRunner().invoke(commands.cli, [command])

    assert result.exit_code == 1
    assert str(failure) in result.output
    assert "synthetic permission denied" in result.output
    assert failure.exists()
