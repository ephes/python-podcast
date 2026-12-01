"""Transport/generation oracle without a browser; real DOM tests remain required."""

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.skipif(shutil.which("node") is None, reason="optional Node transport oracle")
@pytest.mark.parametrize("asset", ["persistent-player.js", "persistent-player.min.js"])
@pytest.mark.parametrize(
    "case",
    [
        "oversize",
        "pending-cancel-declared",
        "pending-cancel-streamed",
        "pending-cancel-read-error",
        "late-superseded",
        "fragment",
        "modified",
        "owned",
        "base",
        "cleanup",
        "assets",
        "utf8-valid",
        "utf8-bad-continuation",
        "utf8-truncated",
        "deadline-cleanup",
        "deadline-process",
    ],
)
def test_navigation_transport_and_retirement(asset, case):
    subprocess.run(
        [
            "node",
            str(ROOT / "tests/js/navigation-runtime.cjs"),
            str(ROOT / "python_podcast/static/js" / asset),
            case,
        ],
        check=True,
        timeout=10,
    )


@pytest.mark.skipif(shutil.which("node") is None, reason="optional Node readiness oracle")
@pytest.mark.parametrize("asset", ["persistent-player.js", "persistent-player.min.js"])
def test_player_readiness_deadline_owner(asset):
    subprocess.run(
        ["node", str(ROOT / "tests/js/player-readiness.cjs"), str(ROOT / "python_podcast/static/js" / asset)],
        check=True,
        timeout=10,
    )


@pytest.mark.skipif(shutil.which("node") is None, reason="optional Node close animation oracle")
@pytest.mark.parametrize("asset", ["persistent-player.js", "persistent-player.min.js"])
def test_player_close_animation_owner(asset):
    subprocess.run(
        ["node", str(ROOT / "tests/js/player-close.cjs"), str(ROOT / "python_podcast/static/js" / asset)],
        check=True,
        timeout=10,
    )
