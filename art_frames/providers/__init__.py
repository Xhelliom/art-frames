"""Museum adapters: browse remotely, import only deliberately selected images. See base for the contract."""

from __future__ import annotations

from dataclasses import dataclass

from ..network import fetch
from . import artic, cleveland, commons, getty, met, nasa, nga, rijks
from .base import LICENSES, WORK_TYPES, Criteria, covers_4k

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


def _adapter(source: str):
    if source not in ADAPTERS:
        raise ValueError("Unknown museum")
    return ADAPTERS[source]


def search(source: str, query: str, page: int = 1, *, artist=False):
    """One numbered page of one museum, for Find art. Each adapter's cursor is its page number."""
    criteria = Criteria(query.strip()[:120], artist=artist)
    items, cursor = _adapter(source).search(criteria, max(1, min(page, 100)))
    return SearchPage(items, cursor is not None)


def import_artwork(library, source: str, object_id):
    adapter = _adapter(source)
    item = adapter.artwork(object_id)  # revalidate source metadata and rights server-side
    image = fetch(item["image"], hosts=adapter.HOSTS)
    fields = ("source", "source_id", "title", "artist", "year", "source_url", "rights")
    return library.add(image, **{field: item[field] for field in fields})


__all__ = [
    "ADAPTERS", "COLLECTIONS", "LICENSES", "PROVIDERS", "WORK_TYPES", "Criteria", "SearchPage",
    "covers_4k", "import_artwork", "search",
]
