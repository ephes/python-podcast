"""Exercise local development recipes with synthetic executables and checkouts."""

import os
import shutil
import signal
import subprocess
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def dev(tmp_path, monkeypatch):
    just = shutil.which("just")
    if just is None:
        pytest.skip("just is required")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    monkeypatch.setenv("PATH", str(bin_dir) + os.pathsep + os.environ["PATH"])

    def stub(name, body):
        script = bin_dir / name
        script.write_text("#!/bin/sh\n" + body)
        script.chmod(0o755)

    def checkout(name):
        repo = tmp_path / name
        repo.mkdir()
        (repo / "logs").mkdir()
        shutil.copy(ROOT / "justfile", repo)
        shutil.copy(ROOT / "Procfile", repo)
        shutil.copytree(ROOT / "scripts", repo / "scripts", ignore=shutil.ignore_patterns("__pycache__"))
        return repo

    def run(repo, recipe):
        return subprocess.run([just, recipe], cwd=repo, capture_output=True, text=True, timeout=15)

    def start(repo, recipe):
        return subprocess.Popen([just, recipe], cwd=repo, start_new_session=True)

    stub("lsof", "exit 1\n")
    return stub, checkout, run, start


def wait_for_file(path):
    deadline = time.monotonic() + 5
    while not path.exists() and time.monotonic() < deadline:
        time.sleep(0.02)
    assert path.exists(), path


def test_cleanup_and_interrupt_are_checkout_scoped(dev):
    stub, checkout, run, start = dev
    stub("uvx", 'trap "exit 130" INT\ntrap "exit 143" TERM\necho $$ > logs/child\nwhile :; do sleep 0.1; done\n')
    first, second = checkout("first"), checkout("second")
    processes = []
    try:
        for repo in (first, second):
            process = start(repo, "dev")
            processes.append(process)
            wait_for_file(repo / "logs/child")
        assert (first / "logs/dev.sock").is_socket()
        os.killpg(processes[0].pid, signal.SIGINT)
        assert processes[0].wait(timeout=10) != 0
        assert not (first / "logs/dev.pid").exists()
        assert not (first / "logs/dev.sock").exists()
        with pytest.raises(ProcessLookupError):
            os.kill(int((first / "logs/child").read_text()), 0)

        # A legacy receipt could contain the PID of a live, unrelated process.
        (first / "logs/dev.pid").write_text((second / "logs/child").read_text())
        result = run(first, "cleanup")
        assert result.returncode == 0, result.stderr
        os.kill(int((second / "logs/child").read_text()), 0)
        assert not (first / "logs/dev.pid").exists()
        assert processes[1].poll() is None
        result = run(second, "cleanup")
        assert result.returncode == 0, result.stderr
        processes[1].wait(timeout=10)
        assert not (second / "logs/dev.sock").exists()
    finally:
        for process, repo in zip(processes, (first, second), strict=False):
            child = repo / "logs/child"
            if child.exists():
                try:
                    os.kill(int(child.read_text()), signal.SIGTERM)
                except ProcessLookupError:
                    pass
            if process.poll() is None:
                os.killpg(process.pid, signal.SIGTERM)
            process.wait(timeout=10)


@pytest.mark.parametrize(("recipe", "args"), [("dev", "start postgres django"), ("dev-all", "start")])
def test_honcho_failure_reaches_caller_and_log(dev, recipe, args):
    stub, checkout, run, _ = dev
    stub(
        "uvx",
        r"""printf '\033[31m%s\033[0m\n' "$*" >&2
exit 23
""",
    )
    repo = checkout(recipe)
    result = run(repo, recipe)
    assert result.returncode == 23, result.stderr
    assert "\x1b[31mhoncho " + args in result.stdout
    assert (repo / "logs/dev.log").read_text() == "honcho " + args + "\n"
    assert not (repo / "logs/dev.pid").exists()
    assert not (repo / "logs/dev.sock").exists()
