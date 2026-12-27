"""Europeana: public-domain and CC0 images of many European collections, from its Search and Record APIs.

It needs the household's API key, a free one, sent as ``X-Api-Key`` (never in an address). Without a key nothing
is asked. The search asks for open, landscape images; its hits have no pixel size, so each one kept has its record
read, and the record is what is trusted:

- the image is the provider's own file (``edmIsShownBy``), over HTTPS, on a host of HOSTS. Europeana links to
  hundreds of sites, many in plain HTTP or gone: only those seen to serve the file are approved;
- every rights statement about it says Public Domain Mark or CC0;
- the record states a JPEG, wider than high, 3840 px wide or more, within the import's limits.

The type of work comes from the record's type terms, only when they all say the same one. The subjects are its
English and French subjects and description: the content filter reads no other language, and a record without
any is a doubt, which the filter leaves out.
"""

from __future__ import annotations

import re
from urllib.parse import urlencode, urlsplit

from ..library import Image
from ..network import get_json
from . import keys
from .base import LIMIT, N_, Criteria, photo_era, resolve

NAME = "Europeana"
COLLECTION_URL = "https://www.europeana.eu/"
KEY_URL = "https://pro.europeana.eu/page/get-api"
NEEDS_KEY = True
KEY_HELP = N_("Paste the API key that Europeana sent you")  # under the field, in the household settings
KEY_KIND = N_("the API key Europeana sent you")  # what a refusal tells to check
API = "https://api.europeana.eu/record/v2"
API_HOSTS = {"api.europeana.eu"}
THUMBNAILS = "https://api.europeana.eu/thumbnail/v2/url.json"
THUMB_HOSTS = {"api.europeana.eu"}
HOSTS = {  # where an image is downloaded from
    "www.mauritshuis.nl", "iip-thumb.smk.dk", "collections.mnaha.lu", "collectie.museumrotterdam.nl",
    "berlin.museum-digital.de", "architekturmuseum.ub.tu-berlin.de", "pub.raa.se", "blm.kulturhotell.se",
    "www.muis.ee", "wmbc.olsztyn.pl", "glam.uni.wroc.pl", "glam.uwr.edu.pl",  # the first redirects to the second
    "lh3.ggpht.com", "lh4.ggpht.com", "lh5.ggpht.com", "lh6.ggpht.com",  # the Rijksmuseum's
    "farm3.staticflickr.com", "farm4.staticflickr.com", "farm6.staticflickr.com", "farm8.staticflickr.com",
    "upload.wikimedia.org",
}
FILTERS = frozenset({"orientation"})  # landscape only: a portrait search has nothing
OFFERS = ("painting", "photograph", "illustration", "print")
OFFERS_4K = True
UNAVAILABLE = None
MIN_WIDTH = 3840
MAX_BYTES = 25_000_000  # of network.fetch
ROWS = 100  # hits read at once: many are on a host we do not take
LAST_HIT = 1000  # the Search API pages no further with "start"
RIGHTS = {
    "http://creativecommons.org/publicdomain/mark/1.0/": "PD",
    "http://creativecommons.org/publicdomain/zero/1.0/": "CC0",
}
TYPES = {  # a type term, in lower case, and the type of work it means
    "painting": "painting", "paintings": "painting",
    "photo": "photograph", "photograph": "photograph", "photographs": "photograph", "photography": "photograph",
    "print": "print", "prints": "print",
    "drawing": "illustration", "drawings": "illustration",
}
ASKED_TYPES = {"painting": "painting", "photograph": "photograph", "illustration": "drawing", "print": "print"}
ENGLISH, FRENCH = ("en", "eng"), ("fr", "fra", "fre")
OBJECT_ID = re.compile(r"([0-9]{1,10}):([A-Za-z0-9_.-]{1,200})")  # "dataset:record", Europeana's /dataset/record


def _headers():
    key = keys.get("europeana")
    if not key:
        raise ValueError("Europeana needs an API key")
    return {"X-Api-Key": key}


def _values(field, languages=None):
    """The texts of a language map ({"en": [...]}), of these languages ("en-GB" is "en") or of all."""
    found = []
    for language, values in (field or {}).items():
        if languages is None or language.split("-")[0].lower() in languages:
            found += values if isinstance(values, list) else [values]
    return [" ".join(value.split()) for value in found if isinstance(value, str) and value.strip()]


def _first(proxies, name):
    """One text of a field: English, then French, then any that is not an address."""
    for languages in (ENGLISH, FRENCH, None):
        for proxy in proxies:
            for value in _values(proxy.get(name), languages):
                if not value.startswith(("http", "#", "urn:")):
                    return value[:300]
    return ""


def _terms(data, name, languages):
    """The words of a field in these languages; an address stands for the label of the entity it names."""
    entities = {entry.get("about"): entry for key in ("concepts", "agents", "places") for entry in data.get(key) or []}
    found = []
    for proxy in data["proxies"]:
        for language, values in (proxy.get(name) or {}).items():
            for value in _values({language: values}):
                if value in entities:
                    found += _values(entities[value].get("prefLabel"), languages)
                elif language.split("-")[0].lower() in languages:
                    found.append(value)
    return list(dict.fromkeys(found))


def _work_type(data):
    """The one type of work the type terms name; None when they name none, or two."""
    found = {TYPES[term.casefold()] for term in _terms(data, "dcType", ENGLISH) if term.casefold() in TYPES}
    return found.pop() if len(found) == 1 else None


def _years(data):
    """The first and last year the providers' own dates say, and the text of the date."""
    texts = [value for proxy in data["proxies"] if not proxy.get("europeanaProxy")
             for name in ("dctermsCreated", "dcDate") for value in _values(proxy.get(name)) if not value.startswith("#")]
    years = []
    for text in texts:
        match = re.fullmatch(r"(\d{4})(?:\s*[-/–]\s*(\d{4}))?", text)
        if not match:
            return (None, None), text[:100]  # a date we cannot read: no era
        years += [int(year) for year in match.groups() if year]
    return ((min(years), max(years)) if years else (None, None)), texts[0] if texts else ""


def _approved(url):
    """Whether this image address is one we may download: HTTPS, on an approved host."""
    parts = urlsplit(url)
    return (parts.scheme == "https" and parts.hostname in HOSTS and not parts.username and not parts.password
            and parts.port in (None, 443))


def _license(statements):
    """"PD" or "CC0" when every rights statement says one of them; CC0 only if all do."""
    found = set()
    for statement in statements:
        values = _values(statement) if isinstance(statement, dict) else statement
        found.update(RIGHTS.get(value) for value in values)
    if not found or None in found:
        raise ValueError("This work is not clearly in the public domain")
    return "CC0" if found == {"CC0"} else "PD"


def _image(data):
    """The provider's image file, its width, height and licence. Raises for any doubt."""
    for aggregation in data["aggregations"]:
        url = str(aggregation.get("edmIsShownBy") or "")
        if not _approved(url):
            continue
        resource = next((w for w in aggregation.get("webResources") or [] if w.get("about") == url), {})
        if not aggregation.get("edmRights"):
            raise ValueError("This work states no rights")
        license = _license([value for value in (
            aggregation["edmRights"], (data.get("europeanaAggregation") or {}).get("edmRights"),
            resource.get("webResourceEdmRights")) if value])
        width, height = resource.get("ebucoreWidth"), resource.get("ebucoreHeight")
        if (resource.get("ebucoreHasMimeType") != "image/jpeg" or not isinstance(width, int)
                or not isinstance(height, int) or not MIN_WIDTH <= width or not 0 < height < width
                or width * height > Image.MAX_IMAGE_PIXELS
                or (resource.get("ebucoreFileByteSize") or 0) > MAX_BYTES):
            raise ValueError("This work has no landscape 4K image we can import")
        return url, width, height, license
    raise ValueError("This work has no image on an approved HTTPS host")


def _candidate(object_id, data):
    if data.get("type") != "IMAGE":
        raise ValueError("This record is not an image")
    url, width, height, license = _image(data)
    proxies = sorted(data["proxies"], key=lambda proxy: bool(proxy.get("europeanaProxy")))  # the provider's first
    organisation = str(next(iter(_values(data["aggregations"][0].get("edmDataProvider"))), ""))
    provider = next((_values(entry.get("prefLabel"), ENGLISH) for entry in data.get("organizations") or []
                     if entry.get("about") == organisation), [])
    work_type = _work_type(data)
    years, year = _years(data)
    subjects = _terms(data, "dcSubject", ENGLISH + FRENCH) + _terms(data, "dcDescription", ENGLISH + FRENCH)
    mark = "CC0" if license == "CC0" else "Public Domain Mark"
    return {
        "source": "europeana",
        "source_id": object_id,
        "title": _first(proxies, "dcTitle") or "Untitled",
        "artist": _first(proxies, "dcCreator"),
        "year": year,
        "work_type": work_type,
        "era": photo_era(work_type, *years),
        "subjects": list(dict.fromkeys(subjects)),
        "license": license,
        "rights": " · ".join(["Public domain", *provider[:1], f"Europeana ({mark})"]),
        "source_url": f"https://www.europeana.eu/item/{object_id.replace(':', '/', 1)}",
        "image": url,
        "thumb": f"{THUMBNAILS}?{urlencode({'uri': url, 'type': 'IMAGE', 'size': 'w400'})}",
        "width": width,
        "height": height,
    }


def artwork(object_id):
    """A fresh record, checked again. Raises ValueError for a work we may not or cannot use."""
    object_id = str(object_id)
    match = OBJECT_ID.fullmatch(object_id)
    if not match:
        raise ValueError("Invalid Europeana record ID")
    headers = _headers()
    answer = get_json(f"{API}/{match[1]}/{match[2]}.json", hosts=API_HOSTS, headers=headers)
    try:
        return _candidate(object_id, answer["object"])
    except (KeyError, TypeError, AttributeError) as error:
        raise ValueError("This record could not be read") from error


def _hit_id(hit):
    """The ID of a search hit worth reading the record of, or None."""
    try:
        object_id = str(hit["id"]).removeprefix("/").replace("/", ":", 1)
        _license([hit["rights"]])
        if hit["type"] == "IMAGE" and OBJECT_ID.fullmatch(object_id) and _approved(str(hit["edmIsShownBy"][0])):
            return object_id
    except (KeyError, IndexError, TypeError, ValueError):
        pass
    return None


def search(criteria: Criteria, cursor: int | None = None):
    """``cursor`` is the rank of the next hit to look at, from 1."""
    words = " ".join(re.findall(r"[^\W_]+", criteria.query)).lower()  # no operators of the query syntax
    if not words or not keys.has("europeana") or criteria.orientation == "portrait":
        return [], None
    start = cursor or 1
    params = [
        ("query", words), ("reusability", "open"), ("media", "true"), ("profile", "rich"),
        ("qf", "TYPE:IMAGE"), ("qf", "IMAGE_ASPECTRATIO:landscape"), ("qf", "IMAGE_SIZE:extra_large"),
        ("qf", "RIGHTS:(" + " OR ".join(f'"{uri}"' for uri in RIGHTS) + ")"),
        ("start", start), ("rows", min(ROWS, LAST_HIT + 1 - start)),
    ]
    if criteria.work_type:
        params.append(("qf", f"what:{ASKED_TYPES[criteria.work_type]}"))
    found = get_json(f"{API}/search.json?{urlencode(params)}", hosts=API_HOSTS, headers=_headers())
    hits = found.get("items") or []
    ids, seen = [], 0
    for hit in hits:
        if len(ids) == LIMIT:
            break
        seen += 1
        object_id = _hit_id(hit)
        if object_id:
            ids.append(object_id)
    following = start + seen
    more = seen and following <= min(int(found.get("totalResults") or 0), LAST_HIT)
    return resolve(ids, artwork), following if more else None


def check_key(key):
    """Ask for no result with this key; FetchError (with its HTTP status) when the answer is not 200."""
    get_json(f"{API}/search.json?{urlencode({'query': 'lake', 'rows': 0})}", hosts=API_HOSTS,
             headers={"X-Api-Key": key})
