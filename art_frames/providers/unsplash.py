"""Unsplash: photographs from its official API, under the Unsplash licence (not public domain).

It needs the household's API key (an Access Key, sent as ``Client-ID``). Without a key nothing is asked.
Unsplash's rules, followed here: images are loaded from images.unsplash.com itself, ``download_location`` is
called when a photograph is imported, and each photograph keeps its credit, "Photo by <name> on Unsplash", with
links to the photographer and to Unsplash (``credit_url`` and ``source_url``).

Only photographs of 3840 px or more on the long side are candidates. Sensitive content is left out twice: the API
is asked for ``content_filter=high``, and the tags go to the content filter as subjects. A photograph without
tags is a doubt, so the filter leaves it out. Unsplash dates a photograph only by its upload, so a candidate has
no year; every one is a modern photograph.
"""

from __future__ import annotations

import logging
import re
from urllib.parse import parse_qsl, quote, urlencode, urlsplit

from ..network import FetchError, get_json
from . import keys
from .base import LIMIT, N_, Criteria, import_size

NAME = "Unsplash"
COLLECTION_URL = "https://unsplash.com/"
KEY_URL = "https://unsplash.com/oauth/applications"
NEEDS_KEY = True
KEY_HELP = N_("Paste the Access Key (not the Secret key)")  # under the field, in the household settings
KEY_KIND = N_("the Access Key")  # what a refusal tells to check
API = "https://api.unsplash.com"
API_HOSTS = {"api.unsplash.com"}
IMAGES = "images.unsplash.com"
HOSTS = {IMAGES}  # where an image is downloaded from
FILTERS = frozenset({"orientation"})
OFFERS = ("photograph",)
OFFERS_4K = False  # the search cannot ask for 4K itself: only the long side is checked here
UNAVAILABLE = None
MIN_SIDE = 3840
PHOTO_ID = re.compile(r"[\w-]{6,40}")
UTM = {"utm_source": "art_frames", "utm_medium": "referral"}

log = logging.getLogger(__name__)


def _headers():
    key = keys.get("unsplash")
    if not key:
        raise ValueError("Unsplash needs an API key")
    return {"Authorization": f"Client-ID {key}"}


def _link(url, host, path_start):
    """An https address on this host, whose path starts so, with the referral parameters Unsplash asks for."""
    parts = urlsplit(str(url))
    if parts.scheme != "https" or parts.hostname != host or not parts.path.startswith(path_start):
        raise ValueError("This photograph has an address that Unsplash does not own")
    return f"https://{host}{parts.path}?{urlencode(UTM)}"


def _image(urls, width, height):
    parts = urlsplit(str(urls["raw"]))
    if parts.scheme != "https" or parts.hostname != IMAGES:
        raise ValueError("This photograph is not on Unsplash's image server")
    size = import_size(width, height)
    query = [*parse_qsl(parts.query), ("w", size[0]), ("h", size[1]), ("fit", "max"), ("fm", "jpg"), ("q", 90)]
    return f"https://{IMAGES}{parts.path}?{urlencode(query)}"


def _thumb(urls):
    parts = urlsplit(str(urls["small"]))
    if parts.scheme != "https" or parts.hostname != IMAGES:
        raise ValueError("This photograph is not on Unsplash's image server")
    return str(urls["small"])


def _candidate(data):
    try:
        width, height = int(data["width"]), int(data["height"])
        if max(width, height) < MIN_SIDE:
            raise ValueError("This photograph is smaller than 4K")
        user = data["user"]
        name = " ".join(str(user["name"]).split())[:300]
        photo_id = str(data["id"])
        if not PHOTO_ID.fullmatch(photo_id) or not name:
            raise ValueError("This photograph has incomplete records")
        tags = list(dict.fromkeys(" ".join(str(tag["title"]).split()) for tag in data.get("tags") or [] if tag.get("title")))
        title = " ".join(str(data.get("alt_description") or data.get("description") or "").split())
        return {
            "source": "unsplash",
            "source_id": photo_id,
            "title": (title or f"Photo by {name}")[:300],
            "artist": name,
            "year": "",
            "work_type": "photograph",
            "era": "modern",
            "subjects": tags,
            "license": "UNSPLASH",
            "rights": "Unsplash License",
            "source_url": _link(data["links"]["html"], "unsplash.com", "/photos/"),
            "credit_url": _link(f"https://unsplash.com/@{quote(str(user['username']), safe='')}", "unsplash.com", "/@"),
            "image": _image(data["urls"], width, height),
            "thumb": _thumb(data["urls"]),
            "width": width,
            "height": height,
            "download_location": _tracking(data["links"]["download_location"]),
        }
    except (KeyError, TypeError, AttributeError):
        raise ValueError("This photograph has incomplete records") from None


def _tracking(url):
    parts = urlsplit(str(url))
    if parts.scheme != "https" or parts.hostname not in API_HOSTS or not parts.path.endswith("/download"):
        raise ValueError("This photograph has an address that Unsplash does not own")
    return str(url)


def artwork(object_id):
    object_id = str(object_id)
    if not PHOTO_ID.fullmatch(object_id):
        raise ValueError("Invalid Unsplash photograph ID")
    headers = _headers()
    return _candidate(get_json(f"{API}/photos/{object_id}", hosts=API_HOSTS, headers=headers))


def search(criteria: Criteria, cursor: int | None = None):
    words = criteria.query.strip()
    begin, end = criteria.period()
    if not words or not keys.has("unsplash") or criteria.work_type == "painting" or (end is not None and end < 1950):
        return [], None
    page = cursor or 1
    params = {"query": words, "page": page, "per_page": LIMIT, "content_filter": "high"}
    if criteria.orientation in ("landscape", "portrait"):
        params["orientation"] = criteria.orientation
    found = get_json(f"{API}/search/photos?{urlencode(params)}", hosts=API_HOSTS, headers=_headers())
    items = []
    for data in found.get("results", []):
        try:
            items.append(_candidate(data))
        except ValueError:
            continue  # too small, or doubtful: left out
    return items, page + 1 if page < int(found.get("total_pages") or 0) else None


def check_key(key):
    """Ask for one photograph with this key; FetchError (with its HTTP status) when the answer is not 200."""
    params = urlencode({"query": "lake", "per_page": 1})
    get_json(f"{API}/search/photos?{params}", hosts=API_HOSTS, headers={"Authorization": f"Client-ID {key}"})


def imported(item):
    """Tell Unsplash a photograph was downloaded, as its API guidelines require. A failure never undoes the import."""
    try:
        get_json(item["download_location"], hosts=API_HOSTS, headers=_headers())
    except (FetchError, OSError, ValueError, KeyError) as error:
        log.warning("Unsplash was not told of a download: %s", type(error).__name__)
