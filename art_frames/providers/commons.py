"""Wikimedia Commons. Licences are mixed and photographs are uneven: only public-domain and CC0
reproductions of paintings pass, never visitors' photos, nor copies of works the museums here offer.
When in doubt, a file is left out. Defects (blur, borders, colour charts, damage) are known only from
the file's name and categories: the image itself is not examined."""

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
# extmetadata "License" values: our code, then the "LicenseShortName" and "Copyrighted" that must agree.
LICENCES = {"pd": ("PD", "Public domain", "False"), "cc0": ("CC0", "CC0", "True")}
# Commons has no category holding every painting. This one marks faithful reproductions of flat works.
REPRODUCTION = "Artworks digital representation of 2D work"
SEARCH = (
    f'filetype:bitmap filew:>{UHD[0] - 1} fileh:>{UHD[1] - 1} incategory:"{REPRODUCTION}"'
    ' incategory:"CC-PD-Mark|CC-Zero"'  # leaves out most CC BY files; the licence is still checked on each one
)
RENDERING, THUMBNAIL = 3840, 960  # two of the widths Wikimedia renders
MIMES = {"image/jpeg", "image/png", "image/tiff"}
IMPORT_BYTES, IMPORT_PIXELS = 25_000_000, 40_000_000  # what the download and the library accept
# Searched in names and categories: room shots (frames, partial views), colour charts and scales, poor
# images, and flat works that are not paintings.
UNWANTED = re.compile(
    r"\b(fram(e|ed|es|ing)|photographs|self-published|taken with|details? (of|from)"
    r"|drawings|prints|engravings|etchings|lithographs|woodcuts|posters|maps|manuscripts"
    r"|colou?r[ -]?(checkers?|charts?|targets?|control (patch(es)?|bars?))|gr[ae]y[ -]?(scales?|cards?)"
    r"|scale bars?|mires?|blurr?(y|ed)|out[ -]of[ -]focus|unsharp|pixell?ated|upscaled|watermark(s|ed)?"
    r"|(low|poor|bad)[ -](quality|resolution))\b",
    re.IGNORECASE,
)
# Searched in categories only: in a title, words such as "torn" or "lost" name the subject.
FLAWED = re.compile(
    r"\b(borders?|uncropped|cropping|to be cropped|passe[ -]?partout"
    r"|damaged?|destroyed|lost (paintings|artworks|works)|torn|ripped|cracked|cracks|flaking"
    r"|deteriorat\w*|vandali[sz]ed|(before|during|awaiting|under) restoration|unrestored"
    r"|faded|washed[ -]out|overexposed|underexposed|glare|moir[eé]|compression artifacts"
    r"|black[ -]and[ -]white|(needing|requiring) \w+( \w+)? (correction|restoration|retouching|cleanup)"
    r"|requiring crop\w*|exhibitions?|visitors|looking at|tapestries|sculptures)\b",
    re.IGNORECASE,
)
LICENCE_DOUBT = re.compile(
    r"^(CC[ -]BY|GFDL)|deletion requests|disputed|licen[cs]e review|copyright violation", re.IGNORECASE
)
PAINTING = re.compile(r"\bpaintings\b", re.IGNORECASE)  # topic categories use the plural
# Categories that say what a painting shows. Without one, its content is unknown.
DEPICTS = re.compile(
    r"\b(paintings|portraits) of\b|\b(in|on) art\b|\bin (history )?paintings\b"
    r"|\b(landscape|portrait|still[ -]life|marine|genre|history|religious|animal|flower|nude|battle|mytholog\w*)"
    r" paintings\b|^(landscapes|portraits|still lifes|seascapes) (in|by|of)\b",
    re.IGNORECASE,
)
LICENCE_MARK = re.compile(r"^(CC-|PD[ -])")
OWN_WORK = re.compile(r"\bown (work|photo\w*)|self[ -]photographed", re.IGNORECASE)
# Quality marks, best first: Commons or Wikipedia featured pictures, quality or valued images, then
# the Google Art Project scans.
MARKS = (
    ({"featured", "potd", "poty"}, re.compile(r"^Featured pictures\b")),
    ({"quality", "valued"}, re.compile(r"^(Quality|Valued) images\b")),
    (set(), re.compile(r"\bGoogle Art Project\b")),
)
# Commons copies much of these museums, which are searched at the source. Other Dutch "Rijksmuseum"
# names belong to other museums.
MUSEUM_COPY = re.compile(
    r"metmuseum\.org|Metropolitan Museum of Art"
    r"|\bnga\.gov|Images from the National Gallery of Art|National Gallery of Art,? Washington"
    r"|rijksmuseum\.nl|hdl\.handle\.net/10934/|\bRijksmuseum\b(?![ -](Twenthe|Kröller|Muiderslot|voor|van)\b)",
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


def _metadata(page):
    return {key: str(item["value"]) for key, item in page["imageinfo"][0]["extmetadata"].items()}


def _licence(meta, categories):
    """Our licence code and label; refused unless every field about the rights is present and agrees."""
    known = LICENCES.get(meta.get("License"))
    if (
        not known
        or (meta.get("LicenseShortName"), meta.get("Copyrighted")) != known[1:]
        or meta.get("Restrictions") != ""
        or meta.get("NonFree", "").casefold() not in ("", "false")
        or any(LICENCE_DOUBT.search(text) for text in categories)
    ):
        raise ValueError("This artwork has no public-domain image available")
    return known[:2]


def _rank(page):
    """0 for the best quality mark, len(MARKS) without any."""
    meta = _metadata(page)
    assessments = set(meta.get("Assessments", "").split("|"))
    categories = meta["Categories"].split("|")
    for rank, (values, category) in enumerate(MARKS):
        if values & assessments or any(category.search(text) for text in categories):
            return rank
    return len(MARKS)


def _subjects(categories):
    if not any(DEPICTS.search(text) for text in categories):
        return []
    return [text for text in categories if not LICENCE_MARK.match(text)]


def _candidate(page):
    info = page["imageinfo"][0]
    meta = _metadata(page)
    categories = meta.get("Categories", "").split("|")
    licence, label = _licence(meta, categories)
    name = page["title"].removeprefix("File:").rsplit(".", 1)[0]
    credit = meta.get("Credit", "")
    source = _plain(credit)
    if (
        REPRODUCTION not in categories
        or not any(PAINTING.search(text) for text in categories)
        or any(UNWANTED.search(text) for text in [*categories, name])
        or any(FLAWED.search(text) for text in categories)
        or not source  # unknown origin
        or OWN_WORK.search(source)  # the uploader's own photograph, not a reproduction
    ):
        raise ValueError("This image is not a clean reproduction of a painting")
    if any(MUSEUM_COPY.search(text) for text in [*categories, credit]):
        raise ValueError("This work is offered by its own museum")
    if info["mime"] not in MIMES or info["width"] < UHD[0] or info["height"] < UHD[1]:
        raise ValueError("This artwork has no 4K image available")
    rendering = _url(info["thumburl"], IMAGE_HOSTS)
    return {
        "source": "commons",
        "source_id": str(positive_id(page["pageid"])),
        "title": _plain(meta.get("ObjectName", ""), english=True) or name[:300],
        "artist": _plain(meta.get("Artist", "")) or "Unknown artist",
        "year": _plain(meta.get("DateTimeOriginal", "")),
        "work_type": "painting",
        "subjects": _subjects(categories),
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
        "iiextmetadatafilter": "|".join((
            "License", "LicenseShortName", "Copyrighted", "Restrictions", "NonFree",
            "ObjectName", "Artist", "DateTimeOriginal", "Credit", "Categories", "Assessments",
        )),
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
    found = []
    # The API lists pages by ID; `index` is their rank in the search.
    for row in sorted(raw.get("query", {}).get("pages", []), key=lambda row: row.get("index", 0)):
        try:
            item = _candidate(row)
        except (ValueError, KeyError, IndexError, TypeError):
            continue
        if not criteria.artist or all(word in item["artist"].casefold() for word in words.casefold().split()):
            found.append((_rank(row), item))
    items = [item for _, item in sorted(found, key=lambda pair: pair[0])]  # quality marks first
    return items, page + 1 if "gsroffset" in raw.get("continue", {}) else None
