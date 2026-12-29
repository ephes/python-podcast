"""
Allowlist of Wagtail document uploads (``WAGTAILDOCS_EXTENSIONS``).

Documents are served from the media origin, so formats a browser renders as a
page there (HTML, SVG, XML, JavaScript) must not be uploadable.
"""

import pytest
from django.conf import settings
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from wagtail.documents import get_document_model
from wagtail.documents.forms import get_document_form
from wagtail.models import Collection, UploadedFile

from python_podcast.core.storage import UPLOAD_CONTENT_TYPES, CustomS3Boto3Storage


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
    "name, stored_type",
    [
        ("documents/slides.pdf", "application/pdf"),
        ("documents/Show.PDF", "application/pdf"),
        ("documents/notes.txt", "text/plain"),
        ("documents/talk.key", "application/octet-stream"),
        # mimetypes.guess_type() would answer text/html or image/svg+xml here.
        ("documents/evil.html", "application/octet-stream"),
        ("documents/evil.svg", "application/octet-stream"),
        # Django's file name cleaning can leave only the suffix.
        ("documents/.pdf", "application/pdf"),
        ("wagtail_uploads/slides.pdf", "application/pdf"),
        ("wagtail_uploads/evil.html", "application/octet-stream"),
    ],
)
def test_document_objects_get_the_content_type_of_their_extension(name, stored_type):
    storage = CustomS3Boto3Storage()
    content = SimpleUploadedFile(name.rsplit("/", 1)[-1], b"content", "text/html")

    assert storage._get_write_parameters(name, content)["ContentType"] == stored_type


def test_other_media_objects_keep_the_storage_default():
    storage = CustomS3Boto3Storage()
    content = SimpleUploadedFile("episode.mp3", b"content", "audio/mpeg")

    assert storage._get_write_parameters("cast_audio/episode.mp3", content)["ContentType"] == "audio/mpeg"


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
    assert set(settings.WAGTAILDOCS_EXTENSIONS) - set(UPLOAD_CONTENT_TYPES) == {"key"}
    active = {"text/html", "application/xhtml+xml", "image/svg+xml", "text/xml", "application/xml", "text/javascript"}
    assert not active & set(UPLOAD_CONTENT_TYPES.values())


@pytest.fixture
def legacy_document(root_collection):
    # Stored before the allowlist: save() does not run the extension check.
    return get_document_model().objects.create(
        title="Old scan", collection=root_collection, file=SimpleUploadedFile("scan.tiff", b"II*\x00")
    )


@pytest.mark.django_db
def test_existing_document_with_another_extension_keeps_title_edits(admin_client, legacy_document):
    response = admin_client.post(
        reverse("wagtaildocs:edit", args=[legacy_document.pk]),
        {"title": "Renamed scan", "collection": legacy_document.collection_id, "tags": ""},
    )

    assert response.status_code == 302
    legacy_document.refresh_from_db()
    assert legacy_document.title == "Renamed scan"
    assert legacy_document.file.name.endswith(".tiff")


@pytest.mark.django_db
def test_existing_document_cannot_be_replaced_by_an_html_file(admin_client, legacy_document):
    response = admin_client.post(
        reverse("wagtaildocs:edit", args=[legacy_document.pk]),
        {
            "title": "Old scan",
            "collection": legacy_document.collection_id,
            "tags": "",
            "file": SimpleUploadedFile("evil.html", b"<script>alert(1)</script>", "text/html"),
        },
    )

    assert response.status_code == 200
    assert "file" in response.context["form"].errors
    legacy_document.refresh_from_db()
    assert legacy_document.file.name.endswith(".tiff")


@pytest.mark.django_db
def test_bulk_upload_does_not_complete_a_file_staged_with_another_extension(admin_client, admin_user, root_collection):
    # Staged before the allowlist (or before an extension left it).
    staged = UploadedFile.objects.create(
        for_content_type=ContentType.objects.get_for_model(get_document_model()),
        uploaded_by_user=admin_user,
        file=SimpleUploadedFile("evil.html", b"<script>alert(1)</script>", "text/html"),
    )

    prefix = f"uploaded-document-{staged.pk}"
    response = admin_client.post(
        reverse("wagtaildocs:create_multiple_from_uploaded_document", args=[staged.pk]),
        {f"{prefix}-title": "Evil", f"{prefix}-collection": root_collection.pk, f"{prefix}-tags": ""},
    )

    assert response.status_code == 200
    assert response.json()["success"] is False
    assert "html" in response.json()["form"]
    assert not get_document_model().objects.exists()
    assert UploadedFile.objects.filter(pk=staged.pk).exists()


@pytest.mark.django_db
def test_bulk_upload_completes_a_staged_file_reduced_to_its_suffix(admin_client, admin_user, root_collection):
    # Django's name cleaning stores "🎙.pdf" as ".pdf".
    staged = UploadedFile.objects.create(
        for_content_type=ContentType.objects.get_for_model(get_document_model()),
        uploaded_by_user=admin_user,
        file=SimpleUploadedFile("🎙.pdf", b"%PDF-1.4", "application/pdf"),
    )
    assert staged.file.name.rsplit("/", 1)[-1].startswith(".pdf")

    prefix = f"uploaded-document-{staged.pk}"
    response = admin_client.post(
        reverse("wagtaildocs:create_multiple_from_uploaded_document", args=[staged.pk]),
        {f"{prefix}-title": "Mic", f"{prefix}-collection": root_collection.pk, f"{prefix}-tags": ""},
    )

    assert response.json()["success"] is True
    assert get_document_model().objects.get().title == "Mic"
