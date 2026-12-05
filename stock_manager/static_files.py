"""Static files served under a name that carries their content hash.

``WHITENOISE_MAX_AGE`` lets a browser keep a static file for thirty days, which
is only safe when a changed file has a new URL. Without the hash the operator's
browser served a month-old ``document-form.js`` and the buttons on the edit page
did nothing: the page was new, the script it loaded was not.
"""

from whitenoise.storage import CompressedManifestStaticFilesStorage


class WarehouseStaticFilesStorage(CompressedManifestStaticFilesStorage):
    # The test suite renders pages without a collectstatic run, so a file that
    # is not in the manifest keeps its plain name instead of raising a 500.
    manifest_strict = False

    def stored_name(self, name):
        """The hashed name when there is one, the plain name otherwise.

        ``manifest_strict = False`` still hashes a file that is not in the
        manifest by reading it from disk, which fails when nothing was
        collected (the test suite, a fresh checkout). The plain name is what
        exists there, and the finders serve it.
        """
        try:
            return super().stored_name(name)
        except ValueError:
            return self.clean_name(name)
