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


def test_locked_allauth_meets_security_floor():
    # 65.23.0 closes a rate-limit bypass through IPv4-mapped IPv6 addresses;
    # 65.21.1 stops rate limits with several windows from sharing a cache entry.
    # The login, failed-login and password-reset limits rely on both
    # (docs/login_rate_limits.rst).
    for version in _locked_versions("django-allauth"):
        assert version in SpecifierSet(">=65.23.0")


def test_locked_gunicorn_meets_security_floor():
    # gunicorn 27 hardens the HTTP parser against request smuggling.
    for version in _locked_versions("gunicorn"):
        assert version in SpecifierSet(">=27.0.1")


def test_locked_docutils_meets_security_floor():
    # 0.23.1 closes a TeX injection through image URIs in the LaTeX writer
    # (CVE-2026-144963) and XSS through image alt texts in the HTML writers
    # (CVE-2026-144966). pyproject.toml overrides Sphinx's older upper bound.
    for version in _locked_versions("docutils"):
        assert version in SpecifierSet(">=0.23.1,<0.24")


def test_locked_sqlparse_meets_security_floor():
    # 0.6.1 fixes CVE-2026-112307.
    for version in _locked_versions("sqlparse"):
        assert version in SpecifierSet(">=0.6.1")
