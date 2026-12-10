import tomllib
from pathlib import Path

from packaging.specifiers import SpecifierSet


def _locked_versions(name):
    with (Path(__file__).resolve().parents[1] / "uv.lock").open("rb") as lockfile:
        packages = tomllib.load(lockfile)["package"]
    versions = [package["version"] for package in packages if package["name"] == name]
    assert versions
    return versions


def test_locked_django_meets_security_floor():
    for version in _locked_versions("django"):
        assert version in SpecifierSet("~=6.1.4")


def test_locked_wagtail_meets_security_floor():
    # 8.1.1 (2026-12-07) carries seven security fixes, among them stored XSS via
    # TableBlock and information disclosure when copying pages recursively.
    for version in _locked_versions("wagtail"):
        assert version in SpecifierSet("~=8.1.1")
