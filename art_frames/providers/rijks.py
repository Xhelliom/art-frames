"""Rijksmuseum, through its Linked Art records and the micr.io IIIF image server.

One work takes four requests (object → VisualItem → DigitalObject → info.json), about 0.7 s. A page is
therefore resolved in parallel, and listings and works are kept for an hour. An import reads a fresh record.

The search API filters a period only through `creationDate`: a year (works dated from or to that year) or a
pattern such as 16??. Periods up to EXACT_YEARS long are asked year by year. Longer ones ask whole
centuries as patterns, which on 2026-12-05 returned only part of the works of the century.

A search shows only works classified as paintings and nothing else. Other or missing types are in doubt. So are
photographs: all 34 looked at on 2026-12-05 were scanned with a margin, a card mount or a backdrop around the
picture, and nothing in the records tells a clean scan apart.
"""

from __future__ import annotations

import re
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from time import monotonic
from urllib.parse import urlencode

from ..library import MAX_SIDE, Image
from ..network import get_json
from .base import LIMIT, UHD, WORK_TYPES, Criteria, pixels, positive_id, resolve

NAME = "Rijksmuseum"
COLLECTION_URL = "https://www.rijksmuseum.nl/en/collection"
SEARCH = "https://data.rijksmuseum.nl/search/collection"
OBJECTS = "https://id.rijksmuseum.nl/"
HOSTS = {"data.rijksmuseum.nl", "id.rijksmuseum.nl", "iiif.micr.io"}
FILTERS = frozenset({"artist", "period", "work_type"})
OFFERS_4K = True
UNAVAILABLE = None
WORKERS = 6
SHOWN_TYPES = frozenset({"painting"})  # the work types a search shows: see above
EXACT_YEARS = 100
CACHE_SECONDS = 3600
CACHE_ENTRIES = 2000
IMAGE = re.compile(r"(https://iiif\.micr\.io/\w+)/full/max/0/default\.jpg")
# The rights of the work's image. The CC0 notice on a record covers only its metadata.
OPEN_RIGHTS = {
    "https://creativecommons.org/publicdomain/zero/1.0/": "CC0",
    "https://creativecommons.org/publicdomain/mark/1.0/": "PD",
}
ENGLISH = "http://vocab.getty.edu/aat/300388277"
PREFERRED = "http://vocab.getty.edu/aat/300404670"
EVIDENCE = re.compile(r" \((?:mentioned|signed)\b[^()]*\)")

_cache: dict = {}
_lock = threading.Lock()


def clear_cache():
    with _lock:
        _cache.clear()


def _cached(key, read):
    with _lock:
        hit = _cache.get(key)
    if hit and hit[0] > monotonic():
        return hit[1]
    value = read()
    with _lock:
        _cache.pop(key, None)
        while len(_cache) >= CACHE_ENTRIES:
            del _cache[next(iter(_cache))]  # the oldest entry
        _cache[key] = (monotonic() + CACHE_SECONDS, value)
    return value


def _get(url):
    return get_json(url, hosts=HOSTS)


def _ids(entries):
    return {entry.get("id") for entry in entries or []}


def _english(entries, key="content"):
    """The English text among language-tagged entries, else the first one."""
    entries = [entry for entry in entries if entry.get(key)]
    english = [entry for entry in entries if ENGLISH in _ids(entry.get("language"))]
    return str((english or entries)[0][key]) if entries else ""


def _title(data):
    names = [entry for entry in data.get("identified_by", []) if entry.get("type") == "Name"]
    preferred = [entry for entry in names if PREFERRED in _ids(entry.get("classified_as"))]
    return _english(preferred or names)


def _notations(entry):
    """The English labels of a person or a type."""
    notation = entry.get("notation") or []
    notation = notation if isinstance(notation, list) else [notation]
    return [str(n["@value"]) for n in notation if n.get("@language") == "en"]


def _artist(production):
    makers = [
        name
        for part in [production, *production.get("part", [])]
        for person in part.get("carried_out_by", [])
        for name in _notations(person)[:1]
    ]
    # An attributed maker is only named in the production's own text.
    named = EVIDENCE.sub("", _english(production.get("referred_to_by", [])))
    return "; ".join(dict.fromkeys(makers)) or named or "Unknown artist"


def _work_type(data):
    labels = {label for entry in data.get("classified_as", []) for label in _notations(entry)}
    # Any other label leaves a doubt: a "carte-de-visite" or an album "page" is also labelled "photograph".
    return next((kind for kind in WORK_TYPES if labels == {kind}), None)


def _import_size(width, height, max_area):
    """The pixel size to import: just enough to cover 3840×2160, never enlarged, within the server's and the
    library's limits. A shape too long for them (beyond about 1:1.5 upright or 3.7:1 wide) gets all they allow.
    """
    cover = max(UHD[0] / width, UHD[1] / height)
    area = min(max_area or Image.MAX_IMAGE_PIXELS, Image.MAX_IMAGE_PIXELS)
    scale = min(1, cover, (area / (width * height)) ** 0.5, MAX_SIDE / max(width, height))
    # Round down to stay within the limits; the margin keeps 3839.9999999 at 3840.
    return int(width * scale + 1e-6), int(height * scale + 1e-6)


def _read(object_id):
    data = _get(OBJECTS + object_id)
    visual = _get(data["shows"][0]["id"])
    rights = [entry.get("id") for right in visual.get("subject_to", []) for entry in right.get("classified_as", [])]
    if not rights or any(right not in OPEN_RIGHTS for right in rights):
        raise ValueError("This artwork has no public-domain image available")
    digital = _get(visual["digitally_shown_by"][0]["id"])
    address = IMAGE.fullmatch(digital["access_point"][0]["id"])
    if not address:
        raise ValueError("This artwork has no approved museum image available")
    base = address[1]
    info = _get(base + "/info.json")
    size = pixels(info.get("width"), info.get("height"))
    if not size["width"]:
        raise ValueError("This artwork has no approved museum image available")
    original = (size["width"], size["height"])
    imported = _import_size(*original, info.get("maxArea"))
    wanted = "max" if imported == original else f"{imported[0]},{imported[1]}"
    license = "CC0" if all(OPEN_RIGHTS[right] == "CC0" for right in rights) else "PD"
    production = data.get("produced_by") or {}
    return {
        "source": "rijks",
        "source_id": object_id,
        "title": _title(data)[:300],
        "artist": _artist(production)[:300],
        "year": _english((production.get("timespan") or {}).get("identified_by", [])),
        "work_type": _work_type(data),
        "image": f"{base}/full/{wanted}/0/default.jpg",
        "thumb": f"{base}/full/{'!640,640' if max(original) > 640 else 'max'}/0/default.jpg",
        "source_url": OBJECTS + object_id,
        "license": license,
        "rights": "Public domain · Rijksmuseum" + (" (CC0)" if license == "CC0" else ""),
        **pixels(*imported),  # not the original's: covers_4k() must judge what an import gets
    }


def artwork(object_id):
    """A fresh record, checked again. Raises ValueError for a work we may not or cannot use."""
    try:
        return _read(str(positive_id(object_id)))
    except (KeyError, IndexError, TypeError, AttributeError) as error:
        raise ValueError("This museum record could not be read") from error


def _record(object_id):
    """The cached candidate of a search result, or None for a refused work. Network failures are not kept."""

    def read():
        try:
            return artwork(object_id)
        except ValueError as error:
            if type(error) is not ValueError:  # FetchError, or an unreadable answer: try again next time
                raise
            return None

    return _cached(("work", object_id), read)


def _candidate(object_id):
    item = _record(object_id)
    if item is None:
        raise ValueError("This artwork has no public-domain image available")
    if item["work_type"] not in SHOWN_TYPES:
        raise ValueError("This artwork's type leaves a doubt")
    return dict(item)


def _dates(begin, end):
    """The creationDate values that cover a period, oldest first."""
    begin = max(0, begin if begin is not None else 0)
    end = min(date.today().year, end if end is not None else date.today().year)
    if end - begin < EXACT_YEARS:
        return [str(year) for year in range(begin, end + 1)]
    dates, year = [], begin
    while year <= end:
        if year % 100 == 0 and year + 99 <= end:
            dates.append(f"{year // 100:02d}??")
            year += 100
        else:
            dates.append(str(year))
            year += 1
    return dates


def _listing(url):
    def read():
        raw = _get(url)
        ids = [str(entry["id"]).rsplit("/", 1)[1] for entry in raw.get("orderedItems", [])]
        return ids, (raw.get("next") or {}).get("id")

    return _cached(("listing", url), read)


def _found(urls):
    """The object IDs of several searches in turn, each followed through its `next` links, without repeats."""
    seen = set()
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        for start in range(0, len(urls), WORKERS):
            for ids, following in list(pool.map(_listing, urls[start : start + WORKERS])):
                while True:
                    for object_id in ids:
                        if object_id not in seen:
                            seen.add(object_id)
                            yield object_id
                    if not following:
                        break
                    ids, following = _listing(following)


def _searches(criteria):
    params = {"creator" if criteria.artist else "title": criteria.query.strip()}
    params["type"] = "painting"  # the only shown type: asking for others would fill pages with hidden works
    params["imageAvailable"] = "true"
    if criteria.date_begin is None and criteria.date_end is None:
        return [f"{SEARCH}?{urlencode(params)}"]
    dates = _dates(criteria.date_begin, criteria.date_end)
    return [f"{SEARCH}?{urlencode({**params, 'creationDate': value})}" for value in dates]


def search(criteria: Criteria, cursor: int | None = None):
    """The API pages by 100 through `next` links; our cursor stays a page number of LIMIT works."""
    if not criteria.query.strip() or criteria.work_type not in (None, *SHOWN_TYPES):
        return [], None
    page = cursor or 1
    first = (page - 1) * LIMIT
    ids = []
    for position, object_id in enumerate(_found(_searches(criteria))):
        if position >= first:
            ids.append(object_id)
        if len(ids) > LIMIT:  # one more than a page: there is a next one
            break
    items = resolve(ids[:LIMIT], _candidate, workers=WORKERS)
    return items, page + 1 if len(ids) > LIMIT else None
