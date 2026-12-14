"""Biodiversity Heritage Library: natural-history plates (birds, plants, insects… of old books) from its API v3.

It needs the household's API key, a free one (``apikey`` parameter). Without a key nothing is asked. This is also how
the plates of Audubon's Birds of America come in: through BHL, never from audubon.org.

Only pages typed "Illustration" are candidates: a page of text, a title page, a cover or a plain mixed page is left
out, as is one whose text names a colour bar, a colour card, a scale bar, a ruler or a calibration target. A plate
needs a clear licence: the record's copyright status must say it is not in copyright (or give a public-domain or CC0
licence); a Creative Commons licence with conditions, an unknown status or none is a doubt, so it is left out.
Only plates whose record states a pixel size of 3840 px or more on the long side are shown; a record without a size
is a doubt too. The subjects are the scientific names found on the page and the title of the book, and a plate
without any is left out by the content filter. The images are BHL's own (``/pageimage/``, ``/pagethumb/``), which redirect to BHL's open-data bucket (IMAGES):
both hosts are approved. Measured on 20 real plates (BHL Flickr uploads, PR text):
/pageimage/ is 1335×2232 to 3425×2220, none reaches 3840 px, and the Internet Archive's original scan (IIIF) has the
same size: BHL scans are rarely 4K at the source, so this adapter will find few plates, and none from most books.
A size is only ever taken from the record, never guessed.

The shapes read here (``PublicationSearch`` with ``searchtype=F`` giving pages with a ``PageID``; ``GetPageMetadata``
giving ``PageUrl``, ``FullSizeImageUrl``, ``ThumbnailUrl``, ``PageTypes``, ``Names``, ``Year``, ``Title``,
``Authors``, ``CopyrightStatus``, ``LicenseUrl``, ``Width`` and ``Height``) follow BHL's API documentation and were
not checked against the live API: see tests/fixtures/providers/bhl.json, which is made by hand.
"""

from __future__ import annotations

import re
from urllib.parse import urlencode, urlsplit

from ..network import get_json
from . import keys
from .base import LIMIT, N_, Criteria, pixels, resolve

NAME = "Biodiversity Heritage Library"
TEST_QUERY = "birds"  # plates of natural history: few are landscapes by name
COLLECTION_URL = "https://www.biodiversitylibrary.org/"
KEY_URL = "https://www.biodiversitylibrary.org/getapikey.aspx"
NEEDS_KEY = True
KEY_HELP = N_("Paste the API key that BHL sent you by email")  # under the field, in the household settings
KEY_KIND = N_("the API key BHL sent you")  # what a refusal tells to check
HOST = "www.biodiversitylibrary.org"
API = f"https://{HOST}/api3"
IMAGES = "bhl-open-data.s3.us-east-2.amazonaws.com"  # where /pageimage/ and /pagethumb/ redirect to
HOSTS = {HOST, IMAGES}
THUMB_HOSTS = HOSTS
THUMB_REDIRECTS = 1  # /pagethumb/ to the bucket
FILTERS = frozenset()  # the API takes no filter of ours: the caller checks the period, orientation and size
OFFERS = ("illustration",)
OFFERS_4K = False  # the search cannot ask for 4K itself: the size of each record is checked here
UNAVAILABLE = None
MIN_SIDE = 3840
PLATE = "Illustration"  # the page type of a plate
NOT_A_PLATE = re.compile(
    r"\b(colou?r (bar|card|chart|checker|target)s?|scale bars?|rulers?|calibration|gr[ae]y (card|scale)|test target)\b",
    re.IGNORECASE,
)
PUBLIC = {"not in copyright", "no known copyright restrictions"}  # of CopyrightStatus, lower case
PUBLIC_LICENSES = (
    "https://creativecommons.org/publicdomain/mark/1.0/",
    "https://creativecommons.org/publicdomain/zero/1.0/",
)
PAGE_ID = re.compile(r"[1-9][0-9]{0,11}")


def _key():
    key = keys.get("bhl")
    if not key:
        raise ValueError("BHL needs an API key")
    return key


def _call(operation, **params):
    """One API call. The key goes in the address, as BHL asks, and nowhere else."""
    query = urlencode({"op": operation, **params, "format": "json", "apikey": _key()})
    answer = get_json(f"{API}?{query}", hosts=HOSTS)
    if str(answer.get("Status", "ok")).lower() != "ok":
        raise ValueError("BHL refused the request")
    return answer.get("Result")


def check_key(key):
    """Ask for one search with this key; FetchError (with its HTTP status) when the answer is not 200."""
    query = urlencode({"op": "PublicationSearch", "searchterm": "lily", "searchtype": "F", "page": 1,
                       "format": "json", "apikey": key})
    if str(get_json(f"{API}?{query}", hosts=HOSTS).get("Status", "ok")).lower() != "ok":
        raise ValueError("BHL refused the request")


def _own(url, path_start):
    parts = urlsplit(str(url))
    if parts.scheme != "https" or parts.hostname != HOST or not parts.path.startswith(path_start):
        raise ValueError("This plate has an address that BHL does not own")
    return f"https://{HOST}{parts.path}"


def _license(data):
    status = " ".join(str(data.get("CopyrightStatus") or "").replace("_", " ").split()).rstrip(".").casefold()
    if status in PUBLIC or str(data.get("LicenseUrl") or "") in PUBLIC_LICENSES:
        return "CC0" if "zero" in str(data.get("LicenseUrl") or "") else "PD"
    raise ValueError("This plate has no clear public-domain licence")


def _text(value, limit=300):
    return " ".join(str(value or "").split())[:limit]


def _candidate(data):
    try:
        page_id = str(data["PageID"])
        if not PAGE_ID.fullmatch(page_id):
            raise ValueError("Invalid BHL page ID")
        kinds = {_text(kind.get("PageTypeName")) for kind in data.get("PageTypes") or [] if isinstance(kind, dict)}
        if kinds != {PLATE}:
            raise ValueError("This page is not only a plate")
        names = [_text(name.get("NameFound"), 120) for name in data.get("Names") or [] if isinstance(name, dict)]
        title = _text(data.get("Title"))
        if NOT_A_PLATE.search(" ".join([title, *names, _text(data.get("OcrText"), 2000)])):
            raise ValueError("This page is a colour card or a ruler")
        license = _license(data)
        size = pixels(data.get("Width"), data.get("Height"))
        if not size["width"] or max(size["width"], size["height"]) < MIN_SIDE:
            raise ValueError("This plate is smaller than 4K, or its size is unknown")
        authors = [_text(a.get("Name"), 120) for a in data.get("Authors") or [] if isinstance(a, dict) and a.get("Name")]
        subjects = list(dict.fromkeys(name for name in [*names[:20], title] if name))
        return {
            "source": "bhl",
            "source_id": page_id,
            "title": title or f"BHL page {page_id}",
            "artist": "; ".join(authors)[:300],
            "year": _text(data.get("Year"), 20),
            "work_type": "illustration",
            "era": None,
            "subjects": subjects,
            "license": license,
            "rights": "Public domain · Biodiversity Heritage Library" + (" (CC0)" if license == "CC0" else ""),
            "source_url": _own(data["PageUrl"], "/page/"),
            "image": _own(data["FullSizeImageUrl"], "/pageimage/"),
            "thumb": _own(data["ThumbnailUrl"], "/pagethumb/"),
            **size,
        }
    except (KeyError, TypeError, AttributeError):
        raise ValueError("This plate has incomplete records") from None


def _record(result):
    return result[0] if isinstance(result, list) and result else result


def artwork(object_id):
    page_id = str(object_id)
    if not PAGE_ID.fullmatch(page_id):
        raise ValueError("Invalid BHL page ID")
    record = _record(_call("GetPageMetadata", pageid=page_id, ocr="t", names="t"))
    if not isinstance(record, dict) or str(record.get("PageID")) != page_id:
        raise ValueError("This BHL record could not be read")
    return _candidate(record)


def _page_ids(result):
    ids = []
    for entry in result or []:
        if not isinstance(entry, dict):
            continue
        for hit in (entry, *(entry.get("Pages") or [])):
            if isinstance(hit, dict) and PAGE_ID.fullmatch(str(hit.get("PageID") or "")):
                ids.append(str(hit["PageID"]))
    return list(dict.fromkeys(ids))


def search(criteria: Criteria, cursor: int | None = None):
    words = criteria.query.strip()
    if not words or not keys.has("bhl") or criteria.work_type not in (None, "illustration") or criteria.era:
        return [], None
    page = cursor or 1
    result = _call("PublicationSearch", searchterm=words, searchtype="F", page=page)
    ids = _page_ids(result)[:LIMIT]
    items = resolve(ids, artwork) if ids else []
    return items, page + 1 if len(ids) >= LIMIT else None
