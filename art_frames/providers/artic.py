"""Art Institute of Chicago. https://api.artic.edu/docs/#images

Its image server refuses clients that do not name themselves (see network.HOST_HEADERS), and a browser cannot
send that header: this server fetches the thumbnails too. It only serves some widths, up to 1686 px, and for
some images it redirects a larger request to 843 px: the stated size can then be above the imported one.
"""

from __future__ import annotations

import json
from urllib.parse import urlencode, urlsplit

from ..network import FetchError, fetch, get_json
from .base import JAPANESE_PRINT, LIMIT, Criteria, photo_era, pixels, positive_id, resolve

NAME = "Art Institute of Chicago"
COLLECTION_URL = "https://www.artic.edu/collection"
API = "https://api.artic.edu/api/v1"
HOSTS = {"api.artic.edu", "www.artic.edu"}
FILTERS = frozenset({"artist", "period", "work_type"})
OFFERS = ("painting", "photograph", "print")
OFFERS_4K = False  # no allowed width reaches 4K
UNAVAILABLE = None
PROXY_THUMBS = True  # the pages show thumbnail(), not the "thumb" address
WIDTHS = (112, 200, 400, 600, 800, 843, 1200, 1686)  # those allowed for public-domain images
THUMB_WIDTH = 843  # the width the museum recommends, and the one it most likely has cached
KEPT_THUMBS = 500
_thumbs: dict[str, str] = {}  # thumbnail addresses of the records read lately, to spare the API a call
TYPE_IDS = {"painting": 1, "photograph": 2, "print": 18}  # artwork_type_id


def _iiif_url(raw):
    """The base of the image addresses, as the API gives it, on an approved host. Without it, no image."""
    url = str((raw.get("config") or {}).get("iiif_url") or "").rstrip("/")
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.hostname not in HOSTS:
        raise ValueError("The museum gave no usable image server address")
    return url


def _width(original, most):
    """The largest allowed width up to ``most`` that does not enlarge the original: the server refuses that."""
    try:
        original = int(original or 0)
    except (TypeError, ValueError):
        original = 0
    if original <= 0:
        return THUMB_WIDTH
    fitting = [width for width in WIDTHS if width <= min(original, most)]
    if not fitting:
        raise ValueError("This artwork's image is too small")
    return fitting[-1]


def thumbnail(object_id) -> bytes:
    """The JPEG thumbnail of a work. Raises when there is none to show."""
    key = str(positive_id(object_id))
    url = _thumbs.get(key) or artwork(key)["thumb"]
    data = fetch(url, hosts=HOSTS, limit=5_000_000)
    if not data.startswith(b"\xff\xd8"):
        raise FetchError("Source sent no image")
    return data


def artwork(object_id):
    object_id = positive_id(object_id)
    raw = get_json(f"{API}/artworks/{object_id}", hosts=HOSTS)
    data = raw["data"]
    if not data.get("is_public_domain") or not data.get("image_id"):
        raise ValueError("This artwork has no public-domain image available")
    thumbnail = data.get("thumbnail") or {}  # its width and height are those of the original image
    subjects = [*(data.get("subject_titles") or []), *(data.get("term_titles") or [])]
    work_type = next((k for k, v in TYPE_IDS.items() if v == data.get("artwork_type_id")), None)
    classes = [text.casefold() for text in data.get("classification_titles") or []]
    if work_type == "print" and data.get("place_of_origin") == "Japan" and "woodblock print" in classes:
        subjects.insert(0, JAPANESE_PRINT)
    original, height = thumbnail.get("width"), thumbnail.get("height")
    image, thumb = _width(original, WIDTHS[-1]), _width(original, THUMB_WIDTH)
    base = f"{_iiif_url(raw)}/{data['image_id']}/full/"
    if len(_thumbs) >= KEPT_THUMBS:
        _thumbs.clear()
    _thumbs[str(object_id)] = f"{base}{thumb},/0/default.jpg"
    size = pixels(original, height)
    if size["width"]:
        size = pixels(image, round(image * size["height"] / size["width"]))
    return {
        "source": "artic",
        "source_id": str(object_id),
        "title": data["title"],
        "artist": data.get("artist_title") or "Unknown artist",
        "year": data.get("date_display", ""),
        "work_type": work_type,
        "era": photo_era(work_type, data.get("date_start"), data.get("date_end")),
        "subjects": list(dict.fromkeys(subjects)),  # the two lists overlap
        "image": f"{base}{image},/0/default.jpg",
        "thumb": _thumbs[str(object_id)],
        "source_url": f"https://www.artic.edu/artworks/{object_id}",
        "license": "CC0",
        "rights": "Public domain · Art Institute of Chicago (CC0)",
        **size,
    }


def _search_parameters(criteria, page):
    dates = dict(zip(("gte", "lte"), criteria.period(), strict=True))
    dates = {key: value for key, value in dates.items() if value is not None}
    if not criteria.artist and not dates and not criteria.work_type:
        return {
            "limit": LIMIT,
            "page": page,
            "fields": "id",
            "q": criteria.query,
            "query[term][is_public_domain]": "true",
        }
    # A structured query must travel inside `params`: the API ignores JSON in a bare `query` parameter.
    body = {"limit": LIMIT, "page": page, "fields": "id"}
    query = {"filter": [{"term": {"is_public_domain": True}}]}
    if criteria.artist:
        query["must"] = [{"match": {"artist_title": criteria.query}}]
    else:
        body["q"] = criteria.query
    if dates:
        query["filter"].append({"range": {"date_start": dates}})
    if criteria.work_type:
        query["filter"].append({"term": {"artwork_type_id": TYPE_IDS[criteria.work_type]}})
    body["query"] = {"bool": query}
    return {"params": json.dumps(body)}


def search(criteria: Criteria, cursor: int | None = None):
    if not criteria.query.strip() or criteria.uhd:
        return [], None
    page = cursor or 1
    raw = get_json(f"{API}/artworks/search?{urlencode(_search_parameters(criteria, page))}", hosts=HOSTS)
    items = resolve([row["id"] for row in raw.get("data", [])][:LIMIT], artwork)
    return items, page + 1 if page < int(raw.get("pagination", {}).get("total_pages", page)) else None
