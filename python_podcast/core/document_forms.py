"""Admin form base for Wagtail documents (``WAGTAILDOCS_DOCUMENT_FORM_BASE``).

Keeps Wagtail's extension check (``WAGTAILDOCS_EXTENSIONS``) from turning the
bulk upload's edit forms into a server error (docs/documents.rst).
"""

from django.core.exceptions import ValidationError
from wagtail.documents.forms import BaseDocumentForm


class DocumentForm(BaseDocumentForm):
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
