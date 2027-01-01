"""SMK, Statens Museum for Kunst (Copenhagen): its open API, no key, and its IIIF image server.

Only works flagged ``public_domain`` with an image, and whose rights are the Public Domain Mark or CC0, come out.
The image is the IIIF one, asked at just the size 4K needs; a work whose long side is under 3840 px is left out.
Without a type of work in the search, only paintings are shown. The records have no subject terms: the
description of the work (when it has one) stands for them, and a work without it is a doubt for the content filter.
"""

from __future__ import annotations

import re
from urllib.parse import urlencode

from ..network import get_json
from .base import LIMIT, Criteria, import_size, photo_era, pixels

NAME = "Statens Museum for Kunst"
COLLECTION_URL = "https://open.smk.dk/"
API = "https://api.smk.dk/api/v1/art"
HOSTS = {"api.smk.dk", "iip.smk.dk", "iip-thumb.smk.dk"}
THUMB_HOSTS = {"iip-thumb.smk.dk"}
FILTERS = frozenset({"work_type"})
OFFERS = ("painting", "photograph")
OFFERS_4K = True
UNAVAILABLE = None
MIN_SIDE = 3840
OBJECT_NUMBER = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,39}")
IIIF = re.compile(r"https://iip\.smk\.dk/iiif/jp2/[\w.-]+\.jp2")
THUMB = re.compile(r"https://iip-thumb\.smk\.dk/iiif/jp2/[\w.-]+\.jp2/full/[!\w,]+/0/default\.jpg")
RIGHTS = {  # the licence of the image, as the record states it
    "https://creativecommons.org/publicdomain/mark/1.0/": "PD",
    "https://creativecommons.org/publicdomain/zero/1.0/": "CC0",
}
NAMES = {"painting": "Painting", "photograph": "Photograph"}  # of `object_names`, and of the search's filter


def _work_type(data):
    names = {entry.get("name") for entry in data.get("object_names") or []}
    return next((key for key, name in NAMES.items() if name in names), None)


def _title(data):
    titles = [entry for entry in data.get("titles") or [] if entry.get("title")]
    english = [entry for entry in titles if entry.get("language") == "engelsk"]
    return str((english or titles)[0]["title"])[:300]


def _year(data):
    dates = data.get("production_date") or []
    return str(dates[0].get("period") or "") if dates else ""


def _years(data):
    dates = data.get("production_date") or [{}]
    return dates[0].get("start", "")[:4], dates[0].get("end", "")[:4]


def _candidate(data):
    number = str(data["object_number"])
    license = RIGHTS.get(data.get("rights"))
    if data.get("public_domain") is not True or not data.get("has_image") or not license:
        raise ValueError("This artwork has no public-domain image available")
    iiif, thumb = str(data.get("image_iiif_id") or ""), str(data.get("image_thumbnail") or "")
    if not IIIF.fullmatch(iiif) or not THUMB.fullmatch(thumb) or not OBJECT_NUMBER.fullmatch(number):
        raise ValueError("This artwork has no approved museum image available")
    original = pixels(data.get("image_width"), data.get("image_height"))
    if not original["width"] or max(original["width"], original["height"]) < MIN_SIDE:
        raise ValueError("This artwork has no 4K image")
    width, height = import_size(original["width"], original["height"])
    if max(width, height) < MIN_SIDE:
        raise ValueError("This image cannot be imported in 4K")
    work_type = _work_type(data)
    if work_type is None:
        raise ValueError("Only paintings and photographs are sure enough")
    return {
        "source": "smk",
        "source_id": number,
        "title": _title(data),
        "artist": "; ".join(str(name) for name in data.get("artist") or [])[:300],
        "year": _year(data),
        "work_type": work_type,
        "era": photo_era(work_type, *_years(data)),
        "subjects": list(dict.fromkeys(str(text) for text in data.get("content_description") or [] if text)),
        "image": f"{iiif}/full/{width},{height}/0/default.jpg",
        "thumb": thumb,
        "source_url": f"https://open.smk.dk/artwork/image/{number}",
        "license": license,
        "rights": "Public domain · Statens Museum for Kunst (" + ("CC0" if license == "CC0" else "Public Domain Mark") + ")",
        "width": width,  # of the image an import gets
        "height": height,
    }


def artwork(object_id):
    """A fresh record, checked again. Raises ValueError for a work we may not or cannot use."""
    number = str(object_id)
    if not OBJECT_NUMBER.fullmatch(number):
        raise ValueError("Invalid museum object ID")
    items = get_json(f"{API}/?{urlencode({'object_number': number, 'lang': 'en'})}", hosts=HOSTS).get("items") or []
    try:
        data = next(item for item in items if item.get("object_number") == number)
        return _candidate(data)
    except (KeyError, IndexError, TypeError, AttributeError, StopIteration) as error:
        raise ValueError("This museum record could not be read") from error


def search(criteria: Criteria, cursor: int | None = None):
    if not criteria.query.strip():
        return [], None
    page = cursor or 1
    kind = NAMES[criteria.work_type or "painting"]
    params = {
        "keys": criteria.query.strip(),
        "filters": f"[has_image:true],[public_domain:true],[object_names:{kind}]",
        "offset": (page - 1) * LIMIT,
        "rows": LIMIT,
        "lang": "en",
    }
    raw = get_json(f"{API}/search/?{urlencode(params)}", hosts=HOSTS)
    items = []
    for row in (raw.get("items") or [])[:LIMIT]:
        try:
            items.append(_candidate(row))
        except (ValueError, KeyError, TypeError, AttributeError):
            continue
    return items, page + 1 if page * LIMIT < int(raw.get("found", 0)) else None
