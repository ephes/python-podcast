"""Storage backends referenced from ``settings.STORAGES``.

This module must stay independent of the settings modules: Django imports a
storage backend by its dotted path when the alias is first used, so a backend
that lives in a settings module re-executes that module inside the running
site. Keep imports here limited to django-storages.
"""

from storages.backends.s3boto3 import S3Boto3Storage

# Wagtail documents and the bulk uploader's staged files. The Content-Type of
# these objects comes from this table, not from the browser's upload header or
# the host's mime.types: "slides.pdf" sent as text/html must not be served as a
# page from the media origin. One entry per WAGTAILDOCS_EXTENSIONS format
# (docs/documents.rst); anything else is application/octet-stream.
UPLOAD_PREFIXES = ("documents/", "wagtail_uploads/")
UPLOAD_CONTENT_TYPES = {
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


def upload_extension(name):
    """Last suffix of a stored name, lower case; ``.pdf`` counts as ``pdf``."""
    basename = name.rsplit("/", 1)[-1]
    return basename.rpartition(".")[2].lower() if "." in basename else ""


def upload_content_type(name):
    """Content-Type for a document or staged upload, by its last suffix."""
    return UPLOAD_CONTENT_TYPES.get(upload_extension(name), FALLBACK_CONTENT_TYPE)


class CustomS3Boto3Storage(S3Boto3Storage):
    """Public media bucket storage that keeps existing object names.

    Uploads get a fresh name instead of replacing an object with the same key,
    and every object is written with a ``public-read`` ACL because feeds and
    pages link to the bucket directly.
    """

    file_overwrite = False
    default_acl = "public-read"

    def get_object_parameters(self, name):
        params = super().get_object_parameters(name)
        if name.startswith(UPLOAD_PREFIXES):
            params["ContentType"] = upload_content_type(name)
        return params
