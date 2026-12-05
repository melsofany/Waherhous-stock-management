"""A static file's URL must change when its content does.

``WHITENOISE_MAX_AGE`` lets a browser keep a static file for thirty days. That is
only safe when the name carries the content hash: without it the operator's
browser served a month-old ``document-form.js`` on the new edit page, and its
buttons did nothing — the page was new, the script it loaded was not.
"""

from django.conf import settings
from django.contrib.staticfiles.storage import HashedFilesMixin
from django.utils.module_loading import import_string


def static_backend():
    return import_string(settings.STORAGES["staticfiles"]["BACKEND"])


def test_the_static_backend_puts_the_content_hash_in_the_name():
    assert issubclass(static_backend(), HashedFilesMixin)


def test_the_long_cache_is_only_safe_because_of_the_hash():
    # The two settings belong together: one without the other is the defect.
    assert settings.WHITENOISE_MAX_AGE >= 60 * 60 * 24
    assert issubclass(static_backend(), HashedFilesMixin)


def test_a_file_missing_from_the_manifest_keeps_its_plain_name():
    # The suite renders pages without a collectstatic run; a missing entry must
    # not turn every page into a 500.
    assert static_backend().manifest_strict is False
