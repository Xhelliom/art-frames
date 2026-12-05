"""Museum adapters: browse remotely, import only deliberately selected images. See base for the contract."""

from __future__ import annotations

import io

from PIL import Image

from ..network import fetch
from . import artic, cleveland, commons, getty, met, nasa, nga, rijks
from .base import CATEGORIES, ERAS, LICENSES, STRICT, WORK_TYPES, ContentFilter, Criteria, covers_4k, pixels
from .content import screen

ADAPTERS = {
    "cleveland": cleveland, "met": met, "artic": artic, "nga": nga, "rijks": rijks, "commons": commons,
    "nasa": nasa, "getty": getty,
}
PROVIDERS = {key: adapter.NAME for key, adapter in ADAPTERS.items()}
COLLECTIONS = {key: adapter.COLLECTION_URL for key, adapter in ADAPTERS.items()}


class Filtered(ValueError):
    """An automatic import the content filter refused."""


def _adapter(source: str):
    if source not in ADAPTERS:
        raise ValueError("Unknown museum")
    return ADAPTERS[source]


def _add(library, item, image, **profile):
    fields = ("source", "source_id", "title", "artist", "year", "source_url", "rights")
    return library.add(image, **{field: item[field] for field in fields}, **profile)


def import_artwork(library, source: str, object_id):
    """Import a work somebody chose by hand."""
    adapter = _adapter(source)
    item = adapter.artwork(object_id)  # revalidate source metadata and rights server-side
    return _add(library, item, fetch(item["image"], hosts=adapter.HOSTS))


def import_discovery(library, source: str, object_id, content=STRICT, *, search_id=None):
    """Import a work nobody looked at, as the saved search ``search_id`` does: a discovery. Raises Filtered
    for a flag or a doubt."""
    adapter = _adapter(source)
    item = adapter.artwork(object_id)

    def check(reasons):
        if reasons:
            raise Filtered("The content filter left this work out: " + ", ".join(reasons))

    check([reason for reason in screen(item, content) if reason != "size"])  # before any download
    image = fetch(item["image"], hosts=adapter.HOSTS)
    if not item.get("width"):  # some records hold no size: read it from the image itself
        try:
            with Image.open(io.BytesIO(image)) as opened:
                item = {**item, **pixels(*opened.size)}
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
            pass
    check(screen(item, content))
    return _add(library, item, image, kind="discovery", search_id=search_id)


__all__ = [
    "ADAPTERS", "CATEGORIES", "COLLECTIONS", "ERAS", "LICENSES", "PROVIDERS", "WORK_TYPES", "ContentFilter", "Criteria",
    "Filtered", "covers_4k", "import_artwork", "import_discovery",
]
