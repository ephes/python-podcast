from __future__ import annotations

from typing import Any

from cast.models.newsletter import NewsletterSettings
from cast.newsletter.mail import enabled_newsletter_site_for, newsletter_template_names
from cast.views.newsletter import NewsletterSignupForm
from django import template
from django.template import Context, TemplateDoesNotExist
from django.template.loader import get_template, select_template
from django.urls import reverse
from django.utils import translation
from django.utils.html import format_html

register = template.Library()

# Templates of django-cast's public newsletter pages (docs/features/newsletter.rst).
PAGE_TEMPLATES = (
    "form.html",
    "subscribe.html",
    "subscribe_done.html",
    "confirm.html",
    "confirm_done.html",
    "confirm_invalid.html",
    "unsubscribe.html",
    "unsubscribe_done.html",
)


@register.simple_tag
def pp_newsletter_language(newsletter_settings: NewsletterSettings) -> str:
    """Language of django-cast's newsletter pages, or "" when it is not certain.

    django-cast picks each page template separately and falls back to English
    for a missing one. Only a language with all page templates is reported, so
    a partly translated language never labels an English page; "" leaves the
    ``lang`` attribute out and the page keeps the layout's language.
    """
    language = newsletter_settings.template_language
    for name in PAGE_TEMPLATES:
        try:
            get_template(f"cast/newsletter/{language}/{name}")
        except TemplateDoesNotExist:
            return ""
    return language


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
