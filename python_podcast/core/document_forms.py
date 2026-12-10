"""Admin form base for Wagtail documents (``WAGTAILDOCS_DOCUMENT_FORM_BASE``).

Documents are public objects on the media origin. ``WAGTAILDOCS_EXTENSIONS``
limits the file names; this form also keeps the browser from choosing how the
object is served, and keeps Wagtail's extension check working in the bulk
upload forms that carry no file field (docs/documents.rst).
"""

from pathlib import Path

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import UploadedFile
from wagtail.documents.forms import BaseDocumentForm

# One type per WAGTAILDOCS_EXTENSIONS entry, looked up by the suffix Wagtail
# validates. Not mimetypes.guess_type(): it reads names like
# "data:text/html,x.pdf" as URLs and depends on the host's mime.types.
CONTENT_TYPES = {
    "csv": "text/csv",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "epub": "application/epub+zip",
    "odp": "application/vnd.oasis.opendocument.presentation",
    "ods": "application/vnd.oasis.opendocument.spreadsheet",
    "odt": "application/vnd.oasis.opendocument.text",
    "pdf": "application/pdf",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "rtf": "application/rtf",
    "txt": "text/plain",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "zip": "application/zip",
}
FALLBACK_CONTENT_TYPE = "application/octet-stream"


def content_type_for(name):
    """Content-Type for a document name, from the suffix Wagtail checks."""
    return CONTENT_TYPES.get(Path(name).suffix[1:].lower(), FALLBACK_CONTENT_TYPE)


class DocumentForm(BaseDocumentForm):
    def clean_file(self):
        file = self.cleaned_data.get("file")
        if isinstance(file, UploadedFile):
            # django-storages writes the upload's Content-Type to the object.
            # The browser's value is client input: "x.pdf" sent as text/html
            # would be served as a page. Derive it from the allowed extension.
            file.content_type = content_type_for(file.name)
        return file

    def _update_errors(self, errors):
        # Document.clean() checks the extension of ``instance.file`` on every
        # save. The bulk upload's edit forms have no file field: for a staged
        # upload the instance has no file yet (its extension was checked when
        # it was uploaded) and for an existing document the file is not
        # changed. Django raises ValueError for an error on a field the form
        # does not have, so the file error is dropped there instead of
        # turning the request into a 500.
        if "file" not in self.fields and hasattr(errors, "error_dict") and "file" in errors.error_dict:
            remaining = {field: messages for field, messages in errors.error_dict.items() if field != "file"}
            if not remaining:
                return
            errors = ValidationError(remaining)
        super()._update_errors(errors)
