"""Storage backends referenced from ``settings.STORAGES``.

This module must stay independent of the settings modules: Django imports a
storage backend by its dotted path when the alias is first used, so a backend
that lives in a settings module re-executes that module inside the running
site. Keep imports here limited to django-storages.
"""

from storages.backends.s3boto3 import S3Boto3Storage


class CustomS3Boto3Storage(S3Boto3Storage):
    """Public media bucket storage that keeps existing object names.

    Uploads get a fresh name instead of replacing an object with the same key,
    and every object is written with a ``public-read`` ACL because feeds and
    pages link to the bucket directly.
    """

    file_overwrite = False
    default_acl = "public-read"
