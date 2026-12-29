from __future__ import annotations

from django import forms
from wagtail import blocks

from python_podcast.pp.show_notes.icons import display_icon, kind_choices, materialize_icon

RICH_TEXT_FEATURES = ["bold", "italic", "link"]


def _kind_block() -> blocks.ChoiceBlock:
    return blocks.ChoiceBlock(choices=kind_choices(), default="auto", label="Symbol")


class HiddenCharBlock(blocks.CharBlock):
    """CharBlock rendered with a hidden admin widget."""

    def __init__(self, **kwargs):  # type: ignore[no-untyped-def]
        super().__init__(**kwargs)
        self.field.widget = forms.HiddenInput()


def _icon_block() -> blocks.CharBlock:
    # Stored concrete icon. It is system-managed from heading/kind and hidden in
    # the editor so old revisions keep rendering even if headings change later.
    return HiddenCharBlock(required=False, default="")


class IconBlockMixin:
    def clean(self, value):  # type: ignore[no-untyped-def]
        value = super().clean(value)  # pyright: ignore[reportAttributeAccessIssue]
        value["icon"] = materialize_icon(value)
        return value

    def get_context(self, value, parent_context=None):  # type: ignore[no-untyped-def]
        context = super().get_context(value, parent_context)  # pyright: ignore[reportAttributeAccessIssue]
        context["display_kind"] = display_icon(value)
        return context


class ShowNoteExtraLinkBlock(blocks.StructBlock):
    title = blocks.CharBlock(label="Titel")
    url = blocks.URLBlock(label="URL")

    class Meta:
        icon = "link"
        label = "Weiterer Link"
        label_format = "{title}"


class ShowNoteLinkItemBlock(blocks.StructBlock):
    prefix = blocks.CharBlock(
        required=False,
        label="Text davor",
        help_text="Text vor dem ersten Link, zum Beispiel „Visualisierungen:“ (freiwillig).",
    )
    title = blocks.CharBlock(label="Titel")
    url = blocks.URLBlock(label="URL")
    # Without a default Wagtail starts with one empty entry, whose required
    # fields then refuse to publish an item that has no extra link.
    extra_links = blocks.ListBlock(ShowNoteExtraLinkBlock(), default=[], label="Weitere Links")
    note = blocks.CharBlock(
        required=False,
        label="Anmerkung",
        help_text="Kurze Anmerkung hinter den Links, zum Beispiel „ab der Stelle mit dem justfile“ (freiwillig).",
    )
    description = blocks.RichTextBlock(
        features=RICH_TEXT_FEATURES,
        required=False,
        label="Beschreibung",
        help_text="Längerer Text unter der Zeile mit den Links. Das meiste passt besser in die Anmerkung.",
    )

    class Meta:
        icon = "link"
        label = "Link"
        label_format = "{title}"


class ShowNoteHeadingBlock(IconBlockMixin, blocks.StructBlock):
    heading = blocks.CharBlock(label="Überschrift")
    kind = _kind_block()
    icon = _icon_block()

    class Meta:
        icon = "title"
        label = "Shownotes: Überschrift"
        template = "cast/pp/show_notes/heading.html"


class ShowNoteSponsorBlock(IconBlockMixin, blocks.StructBlock):
    heading = blocks.CharBlock(default="Sponsor", label="Überschrift")
    kind = _kind_block()
    icon = _icon_block()
    sponsor_name = blocks.CharBlock(label="Name des Sponsors")
    sponsor_url = blocks.URLBlock(label="URL des Sponsors")
    copy = blocks.RichTextBlock(features=RICH_TEXT_FEATURES, required=False, label="Text")
    coupon_code = blocks.CharBlock(required=False, label="Gutscheincode")

    class Meta:
        icon = "tag"
        label = "Shownotes: Sponsor"
        template = "cast/pp/show_notes/sponsor.html"


class ShowNoteLinkListBlock(IconBlockMixin, blocks.StructBlock):
    heading = blocks.CharBlock(default="Links", label="Überschrift")
    show_heading = blocks.BooleanBlock(default=True, required=False, label="Überschrift zeigen")
    show_items = blocks.BooleanBlock(default=True, required=False, label="Links zeigen")
    kind = _kind_block()
    icon = _icon_block()
    intro = blocks.RichTextBlock(features=RICH_TEXT_FEATURES, required=False, label="Einleitung")
    items = blocks.ListBlock(ShowNoteLinkItemBlock(), required=False, label="Links")

    class Meta:
        icon = "link"
        label = "Shownotes: Linkliste"
        template = "cast/pp/show_notes/link_list.html"


def sponsor_block() -> tuple[str, blocks.Block]:
    return "show_note_sponsor", ShowNoteSponsorBlock()


def link_list_block() -> tuple[str, blocks.Block]:
    return "show_note_link_list", ShowNoteLinkListBlock()


def heading_block() -> tuple[str, blocks.Block]:
    return "show_note_heading", ShowNoteHeadingBlock()
