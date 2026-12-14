"""The Metropolitan Museum of Art. Its records have no image size: it is read from the JPEG itself."""

from __future__ import annotations

import http.client
import io
from urllib.parse import urlencode

from PIL import Image

from ..network import fetch, get_json
from .base import JAPANESE_PRINT, LIMIT, Criteria, photo_era, pixels, positive_id, resolve

NAME = "The Metropolitan Museum of Art"
COLLECTION_URL = "https://www.metmuseum.org/art/collection"
API = "https://collectionapi.metmuseum.org/public/collection"
HOSTS = {"collectionapi.metmuseum.org", "images.metmuseum.org"}
THUMB_HOSTS = {"images.metmuseum.org"}
FILTERS = frozenset({"artist", "period", "work_type"})
OFFERS = ("painting", "photograph", "print")
OFFERS_4K = True
UNAVAILABLE = None
HEADER_BYTES = 64 * 1024  # holds the size of every image tried (docs/explorer.md)
MEDIUM = {"painting": "Paintings", "photograph": "Photographs", "print": "Prints"}  # the search's `medium` values


def _work_type(data):
    # Some departments leave the classification empty and only name the object.
    for work_type, medium in MEDIUM.items():
        if data.get("classification") == medium or data.get("objectName") == medium[:-1]:
            return work_type
    return None


def _subjects(data, work_type):
    """The tags; a Japanese woodblock print (culture Japan, woodblock in its name or medium) also gets its subject."""
    subjects = [tag["term"] for tag in data.get("tags") or [] if tag.get("term")]
    woodblock = "woodblock" in f"{data.get('objectName', '')} {data.get('medium', '')}".casefold()
    if work_type == "print" and str(data.get("culture", "")).startswith("Japan") and woodblock:
        subjects.insert(0, JAPANESE_PRINT)
    return subjects


def record(object_id):
    """The museum's own record of an object."""
    return get_json(f"{API}/v1/objects/{positive_id(object_id)}", hosts=HOSTS)


def artwork(object_id):
    return candidate(positive_id(object_id), record(object_id))


def candidate(object_id, data):
    if not data.get("isPublicDomain") or not data.get("primaryImage"):
        raise ValueError("This artwork has no public-domain image available")
    work_type = _work_type(data)
    return {
        "source": "met",
        "source_id": str(object_id),
        "title": data["title"],
        "artist": data.get("artistDisplayName", ""),
        "year": data.get("objectDate", ""),
        "work_type": work_type,
        "era": photo_era(work_type, data.get("objectBeginDate"), data.get("objectEndDate")),
        "subjects": _subjects(data, work_type),
        "image": data["primaryImage"],
        "thumb": data.get("primaryImageSmall") or data["primaryImage"],
        "source_url": f"https://www.metmuseum.org/art/collection/search/{object_id}",
        "license": "CC0",
        "rights": "Public domain · The Met Open Access (CC0)",
        **pixels(None, None),
    }


def image_size(url):
    """Pixel size from the start of the JPEG; unknown when it cannot be read there. Raises when the museum
    does not answer."""
    head = fetch(url, hosts=HOSTS, first=HEADER_BYTES)
    try:
        with Image.open(io.BytesIO(head)) as image:
            return pixels(*image.size)
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        return pixels(None, None)


def _size(url):
    """The same for a search, where an image that does not answer only leaves the size unknown."""
    try:
        return image_size(url)
    except (OSError, ValueError, http.client.HTTPException):
        return pixels(None, None)


def search(criteria: Criteria, cursor: int | None = None):
    if not criteria.query.strip():
        return [], None
    page = cursor or 1
    params = {
        "q": criteria.query,
        "hasImages": "true",
        "artistOrCulture": "true" if criteria.artist else "false",
        "limit": LIMIT,
        "offset": (page - 1) * LIMIT,
    }
    begin, end = criteria.period()
    if begin is not None or end is not None:
        # The API applies a period only when it gets both bounds.
        params["dateBegin"] = -100000 if begin is None else begin
        params["dateEnd"] = 3000 if end is None else end
    if criteria.work_type:
        params["medium"] = MEDIUM[criteria.work_type]
    # v1 search retired in October 2026; v1.1 supplies bounded pagination.
    raw = get_json(f"{API}/v1.1/search?{urlencode(params)}", hosts=HOSTS)

    def sized(object_id):
        # The search ignores isPublicDomain, so artwork() rejects the other works here.
        item = artwork(object_id)
        return {**item, **_size(item["image"])} if criteria.sizes or criteria.uhd else item

    items = resolve((raw.get("objectIDs") or [])[:LIMIT], sized)
    return items, page + 1 if page * LIMIT < int(raw.get("total", 0)) else None
