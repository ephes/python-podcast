import tomllib
from pathlib import Path

from packaging.specifiers import SpecifierSet


def test_locked_django_meets_security_floor():
    with (Path(__file__).resolve().parents[1] / "uv.lock").open("rb") as lockfile:
        packages = tomllib.load(lockfile)["package"]
    versions = [package["version"] for package in packages if package["name"] == "django"]
    assert versions
    for version in versions:
        assert version in SpecifierSet("~=6.1.4")
