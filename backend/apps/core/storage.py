"""Static files with content-hashed names in production, so browsers never run stale CSS or JS."""

from urllib.parse import unquote, urlsplit

from django.contrib.staticfiles.storage import ManifestStaticFilesStorage


def _without_source_maps(patterns):
    """Drop the sourceMappingURL rules: vendored Tabler files point to .map files that are not shipped."""
    keep = []
    for extension, rules in patterns:
        rules = tuple(r for r in rules if "sourceMappingURL" not in (r[0] if isinstance(r, tuple) else r))
        if rules:
            keep.append((extension, rules))
    return tuple(keep)


class FingerprintedStaticStorage(ManifestStaticFilesStorage):
    """app.css → app.3f9c1a2b7d4e.css, referenced through {% static %}; fonts and images in CSS are rewritten too."""

    patterns = _without_source_maps(ManifestStaticFilesStorage.patterns)

    def hashed_name(self, name, content=None, filename=None):
        # Vendored CSS lists fallbacks we do not ship (tabler-icons.ttf after .woff2); leave those
        # references as they are. A missing file referenced by our own CSS still fails collectstatic.
        path = urlsplit(unquote(filename or name)).path.strip()
        if content is None and path.startswith("vendor/") and not self.exists(path):
            return name
        return super().hashed_name(name, content, filename)
