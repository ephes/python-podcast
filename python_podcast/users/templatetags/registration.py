from django import template
from django.conf import settings

register = template.Library()


@register.simple_tag
def registration_open() -> bool:
    """Return whether visitors can create an account, as the account adapters decide it."""
    return bool(getattr(settings, "ACCOUNT_ALLOW_REGISTRATION", True))
