"""Admin form base for Wagtail documents (``WAGTAILDOCS_DOCUMENT_FORM_BASE``).

Keeps Wagtail's extension check (``WAGTAILDOCS_EXTENSIONS``) from turning the
bulk upload's edit forms into a server error, keeps metadata edits of existing
documents possible and checks a staged upload before it becomes a document
(docs/documents.rst).
"""

import re

from django.conf import settings
from django.core.exceptions import NON_FIELD_ERRORS, ValidationError
from django.utils.translation import gettext as _
from wagtail.documents.forms import BaseDocumentForm
from wagtail.models import UploadedFile

from python_podcast.core.storage import upload_extension

# Wagtail's CreateFromUploadedDocumentView names the form of staged upload
# <id> "uploaded-document-<id>" (edit_upload_form_prefix).
STAGED_UPLOAD_PREFIX = re.compile(r"^uploaded-document-(\d+)$")


class DocumentForm(BaseDocumentForm):
    def _staged_upload_errors(self):
        """Extension errors of the staged file this form completes, if any."""
        match = STAGED_UPLOAD_PREFIX.match(self.prefix or "")
        allowed_extensions = getattr(settings, "WAGTAILDOCS_EXTENSIONS", None)
        if match is None or self.instance.pk is not None or not allowed_extensions:
            return []
        upload = UploadedFile.objects.filter(pk=int(match[1])).first()
        if upload is None:
            return []
        # The suffix rule of the storage, not FileExtensionValidator: Django
        # may store "🎙.pdf" as ".pdf", which that validator sees as no suffix.
        extension = upload_extension(upload.file.name)
        if extension in {allowed.lower() for allowed in allowed_extensions}:
            return []
        return [
            _("File extension “%(extension)s” is not allowed. Allowed extensions are: %(allowed_extensions)s.")
            % {"extension": extension, "allowed_extensions": ", ".join(allowed_extensions)}
        ]

    def _update_errors(self, errors):
        # Document.clean() checks the extension of ``instance.file`` on every
        # save. The bulk upload's edit forms have no file field: for a staged
        # upload the instance has no file yet, and for an existing document
        # the file is not changed. Django raises ValueError for an error on a
        # field the form does not have, so the file error is dropped there
        # instead of turning the request into a 500. A staged file is checked
        # here instead, because Wagtail copies it into the document only
        # after the form is valid; a file staged before the allowlist (or
        # before an extension was removed from it) gets a form error.
        # An existing document whose file is kept (no new upload) may have
        # been stored before the allowlist; its title, tags and collection
        # stay editable. A new file is checked as usual.
        keeps_stored_file = "file" not in self.fields or (
            self.instance.pk is not None and "file" not in self.changed_data
        )
        if keeps_stored_file and hasattr(errors, "error_dict") and "file" in errors.error_dict:
            remaining = {field: messages for field, messages in errors.error_dict.items() if field != "file"}
            if "file" not in self.fields:
                staged_errors = self._staged_upload_errors()
                if staged_errors:
                    remaining.setdefault(NON_FIELD_ERRORS, []).extend(staged_errors)
            if not remaining:
                return
            errors = ValidationError(remaining)
        super()._update_errors(errors)
