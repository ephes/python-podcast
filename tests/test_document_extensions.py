"""
Allowlist of Wagtail document uploads (``WAGTAILDOCS_EXTENSIONS``).

Documents are served from the media origin, so formats a browser renders as a
page there (HTML, SVG, XML, JavaScript) must not be uploadable.
"""

import pytest
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from wagtail.documents import get_document_model
from wagtail.documents.forms import get_document_form
from wagtail.models import Collection, UploadedFile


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


@pytest.fixture
def root_collection():
    # The test database is built without migrations, which would add the root.
    return Collection.objects.first() or Collection.add_root(name="Root")


@pytest.mark.parametrize(
    "filename, client_type, stored_type",
    [
        ("slides.pdf", "text/html", "application/pdf"),
        ("notes.txt", "image/svg+xml", "text/plain"),
        ("talk.key", "text/html", "application/octet-stream"),
        ("data:text/html,x.pdf", "text/html", "application/pdf"),
        ("x.html?.pdf", "text/html", "application/pdf"),
        ("Show.PDF", "text/html", "application/pdf"),
    ],
)
@pytest.mark.django_db
def test_upload_content_type_comes_from_the_extension(filename, client_type, stored_type, root_collection):
    form_class = get_document_form(get_document_model())
    form = form_class()
    form.cleaned_data = {"file": SimpleUploadedFile(filename, b"content", client_type)}

    assert form.clean_file().content_type == stored_type


@pytest.mark.django_db
def test_admin_rejects_an_html_upload(admin_client, root_collection):
    Document = get_document_model()
    response = admin_client.post(
        reverse("wagtaildocs:add"),
        {"title": "evil", "file": SimpleUploadedFile("evil.html", b"<script>alert(1)</script>", "text/html")},
    )

    assert response.status_code == 200
    assert "file" in response.context["form"].errors
    assert not Document.objects.exists()


@pytest.mark.django_db
def test_bulk_upload_rejects_an_html_file(admin_client, root_collection):
    response = admin_client.post(
        reverse("wagtaildocs:add_multiple"),
        {"collection": root_collection.pk, "files[]": SimpleUploadedFile("evil.html", b"<p>", "text/html")},
    )

    assert response.json()["success"] is False
    assert not get_document_model().objects.exists()
    assert not UploadedFile.objects.exists()


@pytest.mark.django_db
def test_bulk_upload_completes_a_staged_document_after_metadata_correction(admin_client, root_collection):
    # A title over 255 characters fails the upload form on a field other than
    # the file, so Wagtail stages the file and asks for the metadata.
    upload = admin_client.post(
        reverse("wagtaildocs:add_multiple"),
        {
            "title": "x" * 300,
            "collection": root_collection.pk,
            "files[]": SimpleUploadedFile("slides.pdf", b"%PDF-1.4", "text/html"),
        },
    )
    staged = UploadedFile.objects.get()
    assert upload.json()["success"] is True

    prefix = f"uploaded-document-{staged.pk}"
    response = admin_client.post(
        reverse("wagtaildocs:create_multiple_from_uploaded_document", args=[staged.pk]),
        {f"{prefix}-title": "Slides", f"{prefix}-collection": root_collection.pk, f"{prefix}-tags": ""},
    )

    assert response.status_code == 200
    assert response.json()["success"] is True
    document = get_document_model().objects.get()
    assert document.title == "Slides"
    assert document.file.name.endswith(".pdf")


def test_every_allowed_extension_has_a_fixed_content_type():
    from python_podcast.core.document_forms import CONTENT_TYPES

    assert set(settings.WAGTAILDOCS_EXTENSIONS) - set(CONTENT_TYPES) == {"key"}
    active = {"text/html", "application/xhtml+xml", "image/svg+xml", "text/xml", "application/xml", "text/javascript"}
    assert not active & set(CONTENT_TYPES.values())
