"""Cleveland Museum of Art. We import the print JPEG, at most 3400 px on its long side: never 4K."""

from __future__ import annotations

from urllib.parse import quote, urlencode, urlsplit

from ..network import get_json
from .base import LIMIT, Criteria, photo_era, pixels, positive_id

NAME = "Cleveland Museum of Art"
COLLECTION_URL = "https://www.clevelandart.org/art/collection"
API = "https://openaccess-api.clevelandart.org/api/artworks"
HOSTS = {"openaccess-api.clevelandart.org", "openaccess-cdn.clevelandart.org"}
FILTERS = frozenset({"artist", "period", "work_type"})
OFFERS = ("painting", "photograph")
OFFERS_4K = False
UNAVAILABLE = None
TYPES = {"painting": "Painting", "photograph": "Photograph"}


def _candidate(data):
    images = data.get("images") or {}
    original = images.get("print") or images.get("web") or {}
    image = original.get("url", "")
    thumb = (images.get("web") or {}).get("url", "") or image
    for url in (image, thumb):
        parts = urlsplit(url)
        if (
            parts.scheme != "https"
            or parts.hostname != "openaccess-cdn.clevelandart.org"
            or parts.port not in (None, 443)
            or parts.username
            or parts.password
        ):
            raise ValueError("This artwork has no approved museum image available")
    if data.get("share_license_status") != "CC0":
        raise ValueError("This artwork has no public-domain image available")
    work_type = next((key for key, value in TYPES.items() if value == data.get("type")), None)
    return {
        "source": "cleveland",
        "source_id": str(positive_id(data["id"])),
        "title": data["title"],
        "artist": "; ".join(creator.get("description", "") for creator in data.get("creators", [])),
        "year": data.get("creation_date", ""),
        "work_type": work_type,
        "era": photo_era(work_type, data.get("creation_date_earliest"), data.get("creation_date_latest")),
        "subjects": [],  # the records have no subject field
        "image": image,
        "thumb": thumb,
        "source_url": "https://www.clevelandart.org/art/" + quote(str(data["accession_number"]), safe=""),
        "license": "CC0",
        "rights": "Public domain · Cleveland Museum of Art (CC0)",
        **pixels(original.get("width"), original.get("height")),
    }


def artwork(object_id):
    return _candidate(get_json(f"{API}/{positive_id(object_id)}", hosts=HOSTS)["data"])


def search(criteria: Criteria, cursor: int | None = None):
    if not criteria.query.strip() or criteria.uhd:
        return [], None
    page = cursor or 1
    params = {
        "artists" if criteria.artist else "q": criteria.query,
        "cc0": 1,
        "has_image": 1,
        "limit": LIMIT,
        "skip": (page - 1) * LIMIT,
        "fields": "id,accession_number,title,type,creators,creation_date,creation_date_earliest,"
        "creation_date_latest,share_license_status,images",
    }
    begin, end = criteria.period()
    if begin is not None:
        params["created_after"] = begin
    if end is not None:
        params["created_before"] = end
    if criteria.work_type:
        params["type"] = TYPES[criteria.work_type]
    raw = get_json(f"{API}/?{urlencode(params)}", hosts=HOSTS)
    items = []
    for row in raw.get("data", [])[:LIMIT]:
        try:
            items.append(_candidate(row))
        except (ValueError, KeyError, TypeError):
            continue
    return items, page + 1 if page * LIMIT < int(raw.get("info", {}).get("total", 0)) else None
