from __future__ import annotations

import re
from typing import Any

from cast.newsletter.mail import enabled_newsletter_site_for, newsletter_template_names
from cast.views.newsletter import NewsletterSignupForm
from django import template
from django.template import Context
from django.template.loader import select_template
from django.urls import reverse
from django.utils import translation
from django.utils.html import format_html

register = template.Library()

# Templates of django-cast's public newsletter pages (docs/features/newsletter.rst).
NEWSLETTER_PAGE_TEMPLATE = re.compile(r"cast/newsletter/(?P<language>[a-z]+)/[^/]+\.html")


@register.simple_tag(takes_context=True)
def pp_newsletter_language(context: Context) -> str:
    """Language of the newsletter page being rendered, or "" when it is not known.

    django-cast renders each page from ``cast/newsletter/<language>/<name>``
    and falls back to English for a missing one, with the configured language
    active either way. The directory of the template it picked is therefore
    the language of the text. "" leaves the ``lang`` attribute out and the
    page keeps the layout's language.
    """
    match = NEWSLETTER_PAGE_TEMPLATE.fullmatch(getattr(context, "template_name", None) or "")
    return match["language"] if match else ""


@register.simple_tag(takes_context=True)
def pp_newsletter_signup_form(context: Context, blog: Any) -> str:
    """django-cast's signup form, labelled with the language of the template that rendered it.

    Returns "" when signup is not possible.

    Like django-cast's ``newsletter_signup_form`` tag, but from one read of the
    newsletter settings for both the decision and the language, and empty for
    podcasts with direct or inherited view restrictions, whose signup page
    answers 404. The restriction query only runs when the newsletter is on.
    """
    newsletter_site = enabled_newsletter_site_for(blog) if blog is not None else None
    if newsletter_site is None or blog.get_view_restrictions().exists():
        return ""
    language = newsletter_site.settings.template_language
    form_context = {
        "blog": newsletter_site.blog,
        "form": NewsletterSignupForm(),
        "newsletter_settings": newsletter_site.settings,
        "privacy_url": newsletter_site.settings.privacy_url,
        "subscribe_url": reverse("cast:newsletter-subscribe", kwargs={"slug": newsletter_site.blog.slug}),
    }
    form_template = select_template(newsletter_template_names(language, "form.html"))
    with translation.override(language):
        form = form_template.render(form_context, request=context.get("request"))
    # The language directory of the template django-cast's fallback selected:
    # "cast/newsletter/<language>/form.html".
    form_language = form_template.origin.template_name.split("/")[-2]
    return format_html('<div lang="{}">{}</div>', form_language, form)
