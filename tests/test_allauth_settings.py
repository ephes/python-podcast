"""allauth runs on its current settings names, with the former login and signup rules."""

from allauth.account import app_settings
from django.core import checks


def test_system_checks_report_no_allauth_deprecations():
    messages = [str(message) for message in checks.run_checks(databases=[])]
    assert not [message for message in messages if "ACCOUNT_" in message], messages


def test_login_and_signup_rules_match_the_deprecated_settings():
    # Former ACCOUNT_AUTHENTICATION_METHOD = "username" and ACCOUNT_EMAIL_REQUIRED = True.
    assert app_settings.LOGIN_METHODS == {app_settings.LoginMethod.USERNAME}
    assert app_settings.SIGNUP_FIELDS == {
        "email": {"required": True},
        "username": {"required": True},
        "password1": {"required": True},
        "password2": {"required": True},
    }
