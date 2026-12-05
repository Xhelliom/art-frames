"""Art Institute of Chicago. Its records answer; its image server refuses automated clients."""

from __future__ import annotations

import json
from urllib.parse import urlencode

from ..network import get_json
from .base import LIMIT, Criteria, photo_era, pixels, positive_id, resolve

NAME = "Art Institute of Chicago"
COLLECTION_URL = "https://www.artic.edu/collection"
API = "https://api.artic.edu/api/v1"
HOSTS = {"api.artic.edu", "www.artic.edu"}
FILTERS = frozenset({"artist", "period", "work_type"})
# Measured on 2026-12-05. Searches and imports are still tried, so they work again if the block is lifted.
OFFERS_4K = True
UNAVAILABLE = "The image server refuses automated downloads (Cloudflare, HTTP 403)"
TYPE_IDS = {"painting": 1, "photograph": 2}  # artwork_type_id


def artwork(object_id):
    object_id = positive_id(object_id)
    data = get_json(f"{API}/artworks/{object_id}", hosts=HOSTS)["data"]
    if not data.get("is_public_domain") or not data.get("image_id"):
        raise ValueError("This artwork has no public-domain image available")
    # The documented IIIF image URL is constructed locally, not accepted from a browser.
    base = f"https://www.artic.edu/iiif/2/{data['image_id']}/full/"
    thumbnail = data.get("thumbnail") or {}  # its width and height are those of the original image
    subjects = [*(data.get("subject_titles") or []), *(data.get("term_titles") or [])]
    work_type = next((k for k, v in TYPE_IDS.items() if v == data.get("artwork_type_id")), None)
    return {
        "source": "artic",
        "source_id": str(object_id),
        "title": data["title"],
        "artist": data.get("artist_title") or "Unknown artist",
        "year": data.get("date_display", ""),
        "work_type": work_type,
        "era": photo_era(work_type, data.get("date_start"), data.get("date_end")),
        "subjects": list(dict.fromkeys(subjects)),  # the two lists overlap
        "image": base + "!3840,3840/0/default.jpg",
        "thumb": base + "!640,640/0/default.jpg",
        "source_url": f"https://www.artic.edu/artworks/{object_id}",
        "license": "CC0",
        "rights": "Public domain · Art Institute of Chicago (CC0)",
        **pixels(thumbnail.get("width"), thumbnail.get("height")),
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
    if not criteria.query.strip():
        return [], None
    page = cursor or 1
    raw = get_json(f"{API}/artworks/search?{urlencode(_search_parameters(criteria, page))}", hosts=HOSTS)
    items = resolve([row["id"] for row in raw.get("data", [])][:LIMIT], artwork)
    return items, page + 1 if page < int(raw.get("pagination", {}).get("total_pages", page)) else None
