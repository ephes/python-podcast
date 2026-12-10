"""Admin form base for Wagtail documents (``WAGTAILDOCS_DOCUMENT_FORM_BASE``).

Documents are public objects on the media origin. ``WAGTAILDOCS_EXTENSIONS``
limits the file names; this form also keeps the browser from choosing how the
object is served, and keeps Wagtail's extension check working in the bulk
upload forms that carry no file field (docs/documents.rst).
"""

import mimetypes

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import UploadedFile
from wagtail.documents.forms import BaseDocumentForm

FALLBACK_CONTENT_TYPE = "application/octet-stream"


class DocumentForm(BaseDocumentForm):
    def clean_file(self):
        file = self.cleaned_data.get("file")
        if isinstance(file, UploadedFile):
            # django-storages writes the upload's Content-Type to the object.
            # The browser's value is client input: "x.pdf" sent as text/html
            # would be served as a page. Derive it from the allowed extension.
            file.content_type = mimetypes.guess_type(file.name)[0] or FALLBACK_CONTENT_TYPE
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
