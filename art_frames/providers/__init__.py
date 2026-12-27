"""Museum adapters: browse remotely, import only deliberately selected images. See base for the contract."""

from __future__ import annotations

import io
import sqlite3
import time

from PIL import Image

from ..network import FetchError, fetch
from . import (
    artic,
    bhl,
    cleveland,
    commons,
    europeana,
    getty,
    keys,
    met,
    nasa,
    nga,
    pexels,
    rijks,
    smk,
    unsplash,
)
from .base import CATEGORIES, ERAS, LICENSES, STRICT, WORK_TYPES, ContentFilter, Criteria, covers_4k, pixels
from .content import hurtful, screen

ADAPTERS = {
    "cleveland": cleveland, "met": met, "artic": artic, "nga": nga, "rijks": rijks, "commons": commons,
    "nasa": nasa, "getty": getty, "unsplash": unsplash, "pexels": pexels,
    "smk": smk, "bhl": bhl, "europeana": europeana,
}
PROVIDERS = {key: adapter.NAME for key, adapter in ADAPTERS.items()}
COLLECTIONS = {key: adapter.COLLECTION_URL for key, adapter in ADAPTERS.items()}
# The search_id of a discovery that nothing found: somebody chose it in Explorer, only to show it.
SHOWN_BY_HAND = "explorer"


class Filtered(ValueError):
    """An automatic import the content filter refused."""


def needs_key(source: str) -> bool:
    return bool(getattr(ADAPTERS.get(source), "NEEDS_KEY", False))


def check_key(source: str, key: str) -> str:
    """Ask the provider once whether it accepts this key: "valid", "refused" (it said 401 or 403), or "unverified"
    (no answer to rely on: the network, a limit, a server error). The key is never logged."""
    try:
        ADAPTERS[source].check_key(key)
    except FetchError as error:
        return "refused" if error.status in (401, 403) else "unverified"
    except (OSError, ValueError):
        return "unverified"
    return "valid"


SLOW_SECONDS = 6  # an answer later than this is called slow
BLOCKING = (403, 429, 503)  # what an anti-bot shield or a rate limit answers to a plain request


def test(source: str, *, clock=time.monotonic) -> dict:
    """Try one provider as the searcher would: a small search for landscapes (or the adapter's TEST_QUERY).
    The state is one of "ok", "slow" (it answered, late), "key_needed", "refused" (the saved key was not accepted),
    "blocked" (an anti-bot shield or a limit answered), "unreachable", "nothing_found" (an empty answer),
    "size_unknown" (no image is known to be 4K, and some have no size in a search) and "no_4k" (every size is
    known and too small); "ms" is the time asked."""
    adapter = _adapter(source)
    if needs_key(source):
        key = keys.get(source)
        if not key:
            return {"state": "key_needed", "ms": 0}
        if check_key(source, key) == "refused":
            return {"state": "refused", "ms": 0}
    started = clock()
    try:
        # No ``uhd``: a museum without 4K images would answer nothing at all, and there would be no size to judge.
        query = getattr(adapter, "TEST_QUERY", "landscape")
        found, _next = adapter.search(Criteria(query, orientation="landscape", sizes=True))
    except FetchError as error:
        state = "blocked" if error.status in BLOCKING else "refused" if error.status in (401, 403) else "unreachable"
        return {"state": state, "ms": round((clock() - started) * 1000)}
    except (OSError, ValueError):
        return {"state": "unreachable", "ms": round((clock() - started) * 1000)}
    seconds = clock() - started
    sizes = [(item.get("width"), item.get("height")) for item in found]
    if not sizes:
        state = "nothing_found"
    elif any(covers_4k(*size) for size in sizes):
        state = "slow" if seconds > SLOW_SECONDS else "ok"
    else:
        state = "no_4k" if all(width and height for width, height in sizes) else "size_unknown"
    return {"state": state, "ms": round(seconds * 1000)}


def usable(source: str) -> bool:
    """Whether the provider may be asked: it needs no key, or the household saved one."""
    return not needs_key(source) or keys.has(source)


def _adapter(source: str):
    if source not in ADAPTERS:
        raise ValueError("Unknown museum")
    return ADAPTERS[source]


def _add(library, item, image, **profile):
    fields = ("source", "source_id", "title", "artist", "year", "source_url", "rights")
    return library.add(image, **{field: item[field] for field in fields}, credit_url=item.get("credit_url", ""),
                       **profile)


def _imported(adapter, item):
    """Whatever the provider asks to be told once a work was downloaded (Unsplash: its download_location)."""
    tell = getattr(adapter, "imported", None)
    if tell:
        tell(item)


def import_artwork(library, source: str, object_id, **profile):
    """Import a work somebody chose by hand. ``profile`` goes to Library.add."""
    adapter = _adapter(source)
    item = adapter.artwork(object_id)  # revalidate source metadata and rights server-side
    image = fetch(item["image"], hosts=adapter.HOSTS)
    _imported(adapter, item)
    return _add(library, item, image, **profile)


def import_chosen(library, source: str, object_id: str, *, keep=False):
    """The ID of a work somebody chose in Explorer, imported unless it is already here. With ``keep`` it is in My
    selection, also when it was a discovery. Without, a new one is a discovery, and one already here stays as it is.
    The checks are those of import_artwork: a person saw this work, so it needs no description."""
    art_id = library.find(source, object_id)
    if art_id is None:
        try:
            art_id = import_artwork(library, source, object_id,
                                    **({} if keep else {"kind": "discovery", "search_id": SHOWN_BY_HAND}))
        except sqlite3.IntegrityError:  # shown and kept at once: the other command added it
            art_id = library.find(source, object_id)
            if art_id is None:
                raise
        if not keep:
            library.mark_shown(art_id)  # purge() counts from now, even if the TV then refuses the picture
    if keep:
        library.keep(art_id)
    return art_id


def import_discovery(library, source: str, object_id, content=STRICT, *, search_id=None, reason="", close_to=""):
    """Import a work nobody looked at, as the saved search ``search_id`` does: a discovery. ``reason`` and
    ``close_to`` are kept with it (Library.add). Raises Filtered for a flag or a doubt,
    and for what Art Frames never chooses by itself (content.hurtful)."""
    adapter = _adapter(source)
    item = adapter.artwork(object_id)

    def check(reasons):
        if reasons:
            raise Filtered("The content filter left this work out: " + ", ".join(reasons))

    check(hurtful(item))  # the museum's record may say more than what chose the work
    check([reason for reason in screen(item, content) if reason != "size"])  # before any download
    image = fetch(item["image"], hosts=adapter.HOSTS)
    if not item.get("width"):  # some records hold no size: read it from the image itself
        try:
            with Image.open(io.BytesIO(image)) as opened:
                item = {**item, **pixels(*opened.size)}
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
            pass
    check(screen(item, content))
    _imported(adapter, item)
    return _add(library, item, image, kind="discovery", search_id=search_id, reason=reason, close_to=close_to)


__all__ = [
    "ADAPTERS", "keys", "needs_key", "check_key", "test", "usable", "CATEGORIES", "COLLECTIONS", "ERAS", "LICENSES", "PROVIDERS", "WORK_TYPES", "ContentFilter", "Criteria",
    "Filtered", "covers_4k", "import_artwork", "import_chosen", "import_discovery",
]
