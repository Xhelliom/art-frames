"""Wikimedia Commons. Licences are mixed and photographs are uneven: only public-domain and CC0
reproductions of flat works pass, never visitors' photos, nor copies of works the museums here offer."""

from __future__ import annotations

import re
from html.parser import HTMLParser
from urllib.parse import urlencode, urlsplit, urlunsplit

from ..network import FetchError, get_json
from .base import LIMIT, UHD, Criteria, covers_4k, pixels, positive_id

NAME = "Wikimedia Commons"
COLLECTION_URL = "https://commons.wikimedia.org/wiki/Category:Paintings"
API = "https://commons.wikimedia.org/w/api.php"
IMAGE_HOSTS = {"upload.wikimedia.org", "thumb.wikimedia.org"}
HOSTS = {"commons.wikimedia.org", *IMAGE_HOSTS}
FILTERS = frozenset({"uhd"})  # every search is limited to 4K files
OFFERS_4K = True
UNAVAILABLE = None
LICENCES = {"pd": ("PD", "Public domain"), "cc0": ("CC0", "CC0")}  # extmetadata "License" values
# Commons has no category holding every painting. This one marks faithful reproductions of flat works.
REPRODUCTION = "Artworks digital representation of 2D work"
SEARCH = (
    f'filetype:bitmap filew:>{UHD[0] - 1} fileh:>{UHD[1] - 1} incategory:"{REPRODUCTION}"'
    ' incategory:"CC-PD-Mark|CC-Zero"'  # leaves out most CC BY files; the licence is still checked on each one
)
RENDERING, THUMBNAIL = 3840, 960  # two of the widths Wikimedia renders
MIMES = {"image/jpeg", "image/png", "image/tiff"}
IMPORT_BYTES, IMPORT_PIXELS = 25_000_000, 40_000_000  # what the download and the library accept
# Room shots (frames, reflections, partial views) and flat works that are not paintings.
UNWANTED = re.compile(
    r"\b(framed|frames|photographs|self-published|taken with|details? (of|from)"
    r"|drawings|prints|engravings|etchings|lithographs|woodcuts|posters|maps|manuscripts)\b",
    re.IGNORECASE,
)
# Commons copies much of these two museums, which are searched at the source.
MUSEUM_COPY = re.compile(
    r"metmuseum\.org|Metropolitan Museum of Art"
    r"|\bnga\.gov|Images from the National Gallery of Art|National Gallery of Art,? Washington",
    re.IGNORECASE,
)


class _Text(HTMLParser):
    """The visible text of a metadata value, and the part of it marked as English."""

    VOID = {"br", "img", "hr", "wbr", "input", "meta", "link"}

    def __init__(self):
        super().__init__()
        self.open, self.text, self.english = [], [], []

    def handle_starttag(self, tag, attrs):
        if tag in self.VOID:
            self.text.append(" ")
            return
        attrs = dict(attrs)
        hidden = "display:none" in (attrs.get("style") or "").replace(" ", "")
        self.open.append((tag, hidden, attrs.get("lang") == "en"))

    def handle_endtag(self, tag):
        for index in range(len(self.open) - 1, -1, -1):
            if self.open[index][0] == tag:
                del self.open[index:]
                break

    def handle_data(self, data):
        if any(hidden for _, hidden, _ in self.open):
            return
        self.text.append(data)
        if any(english for _, _, english in self.open):
            self.english.append(data)


def _plain(value, *, english=False):
    parser = _Text()
    parser.feed(str(value))
    parser.close()
    chosen = parser.english if english and "".join(parser.english).strip() else parser.text
    return " ".join("".join(chosen).split())[:300]


def _url(value, hosts):
    parts = urlsplit(value)
    if parts.scheme != "https" or parts.hostname not in hosts or parts.netloc != parts.hostname:
        raise ValueError("This artwork has no approved Wikimedia address")
    return urlunsplit(parts._replace(query="", fragment=""))  # drops the API's tracking parameters


def _image(info, rendering):
    """The 3840 px wide rendering; the original for a panorama, whose rendering is too low for 4K."""
    if covers_4k(info["thumbwidth"], info["thumbheight"]):
        if info["thumbwidth"] * info["thumbheight"] <= IMPORT_PIXELS:
            return rendering
    elif (
        info["mime"] != "image/tiff"
        and info["size"] <= IMPORT_BYTES
        and info["width"] * info["height"] <= IMPORT_PIXELS
    ):
        return _url(info["url"], IMAGE_HOSTS)
    raise ValueError("This image is too large to import in 4K")


def _candidate(page):
    info = page["imageinfo"][0]
    meta = {key: str(item.get("value", "")) for key, item in info["extmetadata"].items()}
    if meta.get("License") not in LICENCES:
        raise ValueError("This artwork has no public-domain image available")
    categories = meta.get("Categories", "").split("|")
    name = page["title"].removeprefix("File:").rsplit(".", 1)[0]
    credit = meta.get("Credit", "")
    if (
        REPRODUCTION not in categories
        or any(UNWANTED.search(text) for text in [*categories, name])
        or _plain(credit).casefold() == "own work"  # the uploader's own photograph, not a reproduction
    ):
        raise ValueError("This image is not a clean reproduction of a painting")
    if any(MUSEUM_COPY.search(text) for text in [*categories, credit]):
        raise ValueError("This work is offered by its own museum")
    if info["mime"] not in MIMES or info["width"] < UHD[0] or info["height"] < UHD[1]:
        raise ValueError("This artwork has no 4K image available")
    licence, label = LICENCES[meta["License"]]
    rendering = _url(info["thumburl"], IMAGE_HOSTS)
    return {
        "source": "commons",
        "source_id": str(positive_id(page["pageid"])),
        "title": _plain(meta.get("ObjectName", ""), english=True) or name[:300],
        "artist": _plain(meta.get("Artist", "")) or "Unknown artist",
        "year": _plain(meta.get("DateTimeOriginal", "")),
        "work_type": "painting" if any("painting" in text.casefold() for text in categories) else None,
        "image": _image(info, rendering),
        "thumb": rendering.replace(f"/{RENDERING}px-", f"/{THUMBNAIL}px-"),
        "source_url": _url(info["descriptionurl"], {"commons.wikimedia.org"}),
        "license": licence,
        "rights": f"{label} · {NAME}",
        **pixels(info["width"], info["height"]),
    }


def _query(**params):
    params = {
        "action": "query",
        "format": "json",
        "formatversion": 2,
        "prop": "imageinfo",
        "iiprop": "url|size|mime|extmetadata",
        "iiurlwidth": RENDERING,
        "iiextmetadatalanguage": "en",
        "iiextmetadatafilter": "License|ObjectName|Artist|DateTimeOriginal|Credit|Categories",
        "uselang": "en",
        **params,
    }
    raw = get_json(f"{API}?{urlencode(params)}", hosts=HOSTS)
    if "error" in raw:
        raise FetchError("Wikimedia Commons refused the request")
    return raw


def artwork(object_id):
    pages = _query(pageids=positive_id(object_id)).get("query", {}).get("pages", [])
    try:
        return _candidate(pages[0])
    except (KeyError, IndexError, TypeError):
        raise ValueError("This artwork has no public-domain image available") from None


def search(criteria: Criteria, cursor: int | None = None):
    words = criteria.query.replace('"', " ").strip()  # a quote could swallow the filters
    if not words or criteria.work_type == "photograph":
        return [], None
    page = cursor or 1
    raw = _query(
        generator="search",
        gsrnamespace=6,  # files
        gsrsearch=f"{SEARCH} {words}",
        gsrlimit=LIMIT,
        gsroffset=(page - 1) * LIMIT,
    )
    items = []
    # The API lists pages by ID; `index` is their rank in the search.
    for row in sorted(raw.get("query", {}).get("pages", []), key=lambda row: row.get("index", 0)):
        try:
            item = _candidate(row)
        except (ValueError, KeyError, IndexError, TypeError):
            continue
        if not criteria.artist or all(word in item["artist"].casefold() for word in words.casefold().split()):
            items.append(item)
    return items, page + 1 if "gsroffset" in raw.get("continue", {}) else None
