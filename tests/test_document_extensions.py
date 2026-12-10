"""
Allowlist of Wagtail document uploads (``WAGTAILDOCS_EXTENSIONS``).

Documents are served from the media origin, so formats a browser renders as a
page there (HTML, SVG, XML, JavaScript) must not be uploadable.
"""

import pytest
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from wagtail.documents import get_document_model
from wagtail.documents.forms import get_document_form


def make_document(filename):
    Document = get_document_model()
    return Document(title=filename, collection_id=1, file=SimpleUploadedFile(filename, b"content"))


@pytest.mark.parametrize("filename", ["evil.html", "evil.htm", "evil.svg", "evil.xml", "evil.js", "EVIL.HTML"])
def test_upload_of_active_content_is_rejected(filename):
    with pytest.raises(ValidationError) as excinfo:
        make_document(filename).clean()

    assert "file" in excinfo.value.message_dict


@pytest.mark.parametrize("filename", ["slides.pdf", "notes.txt", "archive.zip", "Show.PDF"])
def test_upload_of_allowed_formats_passes(filename):
    make_document(filename).clean()


def test_allowlist_contains_no_format_a_browser_renders_as_a_page():
    rendered = {"htm", "html", "xhtml", "svg", "svgz", "xml", "js", "mjs", "shtml"}

    assert settings.WAGTAILDOCS_EXTENSIONS
    assert not rendered & {extension.lower() for extension in settings.WAGTAILDOCS_EXTENSIONS}


def test_admin_upload_form_names_the_supported_formats():
    form_class = get_document_form(get_document_model())

    assert "PDF" in form_class.base_fields["file"].help_text


@pytest.mark.django_db
def test_admin_rejects_an_html_upload(admin_client):
    from django.urls import reverse
    from wagtail.models import Collection

    # The test database is built without migrations, which would add the root.
    if not Collection.objects.exists():
        Collection.add_root(name="Root")
    Document = get_document_model()
    response = admin_client.post(
        reverse("wagtaildocs:add"),
        {"title": "evil", "file": SimpleUploadedFile("evil.html", b"<script>alert(1)</script>", "text/html")},
    )

    assert response.status_code == 200
    assert "file" in response.context["form"].errors
    assert not Document.objects.exists()
