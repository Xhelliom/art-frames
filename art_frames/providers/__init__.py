"""Museum adapters: browse remotely, import only deliberately selected images. See base for the contract."""

from __future__ import annotations

import io
from dataclasses import dataclass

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


@dataclass
class SearchPage:
    items: list[dict]
    has_more: bool = False
    hidden: int = 0  # works the content filter left out of this page


class Filtered(ValueError):
    """An automatic import the content filter refused."""


def _adapter(source: str):
    if source not in ADAPTERS:
        raise ValueError("Unknown museum")
    return ADAPTERS[source]


def search(source: str, query: str, page: int = 1, *, artist=False, era=None, content=STRICT, reveal=False):
    """One numbered page of one museum, for Find art. Each adapter's cursor is its page number.

    ``era``, one of ERAS, keeps only photographs surely of that era.

    Works the content filter leaves out are only counted, unless ``reveal``: each item then has ``flagged``,
    the reasons it would be left out.
    """
    criteria = Criteria(query.strip()[:120], artist=artist, sizes=True, content=content, era=era)
    items, cursor = _adapter(source).search(criteria, max(1, min(page, 100)))
    items = [item for item in items if item.get("thumb")]  # no picture, no result
    if era:
        items = [item for item in items if item.get("era") == era]
    screened = [{**item, "flagged": screen(item, content)} for item in items]
    kept = [item for item in screened if reveal or not item["flagged"]]
    return SearchPage(kept, cursor is not None, len(screened) - len(kept))


def _add(library, item, image):
    fields = ("source", "source_id", "title", "artist", "year", "source_url", "rights")
    return library.add(image, **{field: item[field] for field in fields})


def import_artwork(library, source: str, object_id):
    """Import a work somebody chose by hand."""
    adapter = _adapter(source)
    item = adapter.artwork(object_id)  # revalidate source metadata and rights server-side
    return _add(library, item, fetch(item["image"], hosts=adapter.HOSTS))


def import_discovery(library, source: str, object_id, content=STRICT):
    """Import a work nobody looked at, as a saved search does. Raises Filtered for a flag or a doubt."""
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
    return _add(library, item, image)


__all__ = [
    "ADAPTERS", "CATEGORIES", "COLLECTIONS", "ERAS", "LICENSES", "PROVIDERS", "WORK_TYPES", "ContentFilter", "Criteria",
    "Filtered", "SearchPage", "covers_4k", "import_artwork", "import_discovery", "search",
]
