"""Pexels: photographs from its official API, under the Pexels licence (not public domain).

It needs the household's API key, sent as the ``Authorization`` header. Without a key nothing is asked.
Images are loaded from images.pexels.com, and each photograph keeps its credit, "Photo by <name> on Pexels", with
links to the photographer and to Pexels (``credit_url`` and ``source_url``).

Only photographs of 3840 px or more on the long side are candidates (``src.original``). Pexels has no content
filter and no tags: the description (``alt``) is the only text, and it feeds the content filter as title and
subject. A photograph without a description is a doubt, so the filter leaves it out. Pexels gives no date, so a
candidate has no year; every one is a modern photograph.
"""

from __future__ import annotations

from urllib.parse import urlencode, urlsplit

from ..network import get_json
from . import keys
from .base import LIMIT, N_, Criteria, import_size

NAME = "Pexels"
COLLECTION_URL = "https://www.pexels.com/"
KEY_URL = "https://www.pexels.com/api/new/"
NEEDS_KEY = True
KEY_HELP = N_("Paste the API key of your Pexels account")  # under the field, in the household settings
KEY_KIND = N_("the API key of your Pexels account")  # what a refusal tells to check
API = "https://api.pexels.com/v1"
API_HOSTS = {"api.pexels.com"}
IMAGES = "images.pexels.com"
HOSTS = {IMAGES}  # where an image is downloaded from
THUMB_HOSTS = {IMAGES}
FILTERS = frozenset({"orientation"})
OFFERS = ("photograph",)
OFFERS_4K = False  # the search cannot ask for 4K itself: only the long side is checked here
UNAVAILABLE = None
MIN_SIDE = 3840


def _headers():
    key = keys.get("pexels")
    if not key:
        raise ValueError("Pexels needs an API key")
    return {"Authorization": key}


def _link(url, path_start):
    """An https address on pexels.com whose path starts so."""
    parts = urlsplit(str(url))
    if parts.scheme != "https" or parts.hostname not in ("www.pexels.com", "pexels.com") \
            or not parts.path.startswith(path_start):
        raise ValueError("This photograph has an address that Pexels does not own")
    return f"https://www.pexels.com{parts.path}"


def _on_pexels_images(url):
    parts = urlsplit(str(url))
    if parts.scheme != "https" or parts.hostname != IMAGES:
        raise ValueError("This photograph is not on Pexels' image server")
    return parts


def _image(url, width, height):
    parts = _on_pexels_images(url)
    size = import_size(width, height)
    return f"https://{IMAGES}{parts.path}?{urlencode({'auto': 'compress', 'cs': 'tinysrgb', 'w': size[0]})}"


def _candidate(data):
    try:
        width, height = int(data["width"]), int(data["height"])
        if max(width, height) < MIN_SIDE:
            raise ValueError("This photograph is smaller than 4K")
        name = " ".join(str(data["photographer"]).split())[:300]
        photo_id = int(data["id"])
        if photo_id <= 0 or not name:
            raise ValueError("This photograph has incomplete records")
        description = " ".join(str(data.get("alt") or "").split())[:300]
        src = data["src"]
        _on_pexels_images(src["medium"])
        return {
            "source": "pexels",
            "source_id": str(photo_id),
            "title": description or f"Photo by {name}",
            "artist": name,
            "year": "",
            "work_type": "photograph",
            "era": "modern",
            "subjects": [description] if description else [],
            "license": "PEXELS",
            "rights": "Pexels License",
            "source_url": _link(data["url"], "/photo/"),
            "credit_url": _link(data["photographer_url"], "/@"),
            "image": _image(src["original"], width, height),
            "thumb": str(src["medium"]),
            "width": width,
            "height": height,
        }
    except (KeyError, TypeError, AttributeError):
        raise ValueError("This photograph has incomplete records") from None


def artwork(object_id):
    try:
        photo_id = int(object_id)
    except (TypeError, ValueError):
        raise ValueError("Invalid Pexels photograph ID") from None
    if photo_id <= 0:
        raise ValueError("Invalid Pexels photograph ID")
    headers = _headers()
    return _candidate(get_json(f"{API}/photos/{photo_id}", hosts=API_HOSTS, headers=headers))


def search(criteria: Criteria, cursor: int | None = None):
    words = criteria.query.strip()
    begin, end = criteria.period()
    if not words or not keys.has("pexels") or criteria.work_type == "painting" or (end is not None and end < 1950):
        return [], None
    page = cursor or 1
    params = {"query": words, "page": page, "per_page": min(LIMIT, 80)}
    if criteria.orientation in ("landscape", "portrait"):
        params["orientation"] = criteria.orientation
    found = get_json(f"{API}/search?{urlencode(params)}", hosts=API_HOSTS, headers=_headers())
    items = []
    for data in found.get("photos", []):
        try:
            items.append(_candidate(data))
        except ValueError:
            continue  # too small, or doubtful: left out
    return items, page + 1 if found.get("next_page") else None


def check_key(key):
    """Ask for one photograph with this key; FetchError (with its HTTP status) when the answer is not 200."""
    params = urlencode({"query": "lake", "per_page": 1})
    get_json(f"{API}/search?{params}", hosts=API_HOSTS, headers={"Authorization": key})
