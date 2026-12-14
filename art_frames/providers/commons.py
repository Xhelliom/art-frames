"""Wikimedia Commons. Licences are mixed and photographs are uneven: only public-domain and CC0 files pass
(CC BY and CC BY-SA too for the listed painters, below), never copies of works the museums here offer. A search shows reproductions of paintings, never visitors'
photos of them, or, when asked for photographs, those of three pools: Featured pictures, Quality images and
Carol M. Highsmith's. When in doubt, a file is left out. Defects (blur, borders, colour charts, damage) are
known only from the file's name and categories, and only looked for in paintings: the image itself is not
examined.

A photograph's era comes from its date, read only in a few plain forms. It stays unknown when a camera's data give a
date before DIGITAL, or when a modern date contradicts a name or category that marks an old picture, such as the day
of a scan.

A photograph's subjects are its categories and, from its structured data, the sensitive things it depicts.
A print is a Japanese woodblock print (ukiyo-e) of Commons' own "Ukiyo-e" categories, in a 4K file; its subjects are
"Japan / ukiyo-e" and its categories.
commons_artists.json lists painters who publish their own paintings. A file of their account, in their category, is
theirs: it needs no "reproduction" category, may be their own work, and may be under the licences listed for
them (CC0, CC BY or CC BY-SA). Its credit then names them, and it always has a default subject, or the content
filter would hide an abstract painting. Works made with someone else are left out, and so is anything in doubt.

A painter marked "vrt" has their paintings chosen one by one ("pages"), whoever uploaded them: each file must
still carry Commons' confirmation that the permission of its rights holder was received (a VRT ticket).

An illustrator of that list has their files chosen one by one instead ("pages"), since their account's copies on
Commons, by others, also hold sketches and commissions. A chosen file must still give their own site as its
source. A search reads all the chosen files, PAGE_IDS per call, and keeps those whose names or categories hold
its words.

A TIFF is never downloaded: Wikimedia's JPEG rendering of it is.

Wikimedia limits the pace of requests: API calls are spaced, and a search's answers are kept for an hour.
A refusal (HTTP 429) is raised, so that only this source is unavailable for that search.
"""

from __future__ import annotations

import json
import re
import threading
from contextlib import contextmanager
from html.parser import HTMLParser
from math import ceil
from pathlib import Path
from time import monotonic, sleep
from urllib.parse import unquote, urlencode, urlsplit, urlunsplit

from ..network import FetchError, get_json
from .base import JAPANESE_PRINT, LIMIT, MAX_UPSCALE, UHD, Criteria, covers_4k, photo_era, pixels, positive_id

NAME = "Wikimedia Commons"
COLLECTION_URL = "https://commons.wikimedia.org/wiki/Category:Paintings"
API = "https://commons.wikimedia.org/w/api.php"
IMAGE_HOSTS = {"upload.wikimedia.org", "thumb.wikimedia.org"}
HOSTS = {"commons.wikimedia.org", *IMAGE_HOSTS}
THUMB_HOSTS = IMAGE_HOSTS
FILTERS = frozenset({"work_type", "uhd"})  # every search is limited to 4K files of one type
OFFERS = ("painting", "photograph", "illustration", "print")
OFFERS_4K = True
UNAVAILABLE = None
# extmetadata "License" values: our code, then the "LicenseShortName" and "Copyrighted" that must agree.
LICENCES = {"pd": ("PD", "Public domain", "False"), "cc0": ("CC0", "CC0", "True")}
# The only other licences a listed painter may choose, in the same form.
ATTRIBUTION = {
    f"cc-{kind}-{v}": (f"CC-{kind.upper()}-{v}", f"CC {kind.upper()} {v}", "True")
    for kind in ("by", "by-sa") for v in ("2.0", "3.0", "4.0")
}
VRT = "Items with VRTS permission confirmed"  # Commons' category for a verified permission
PAGE_IDS = 50  # the API's limit for one call
ARTISTS = tuple(json.loads(Path(__file__).with_name("commons_artists.json").read_text(encoding="utf-8")))
# Commons has no category holding every painting. This one marks faithful reproductions of flat works.
REPRODUCTION = "Artworks digital representation of 2D work"
SEARCH = (
    f'filetype:bitmap filew:>{UHD[0] - 1} fileh:>{UHD[1] - 1} incategory:"{REPRODUCTION}"'
    ' incategory:"CC-PD-Mark|CC-Zero"'  # leaves out most CC BY files; the licence is still checked on each one
)
# Categories of Japanese woodblock prints: "Ukiyo-e" itself and the prints of an artist ("Ukiyo-e prints by ...").
UKIYO_ROOTS = ("Ukiyo-e", "Ukiyo-e prints")
UKIYO = re.compile(r"^Ukiyo-e\b|\bukiyo-e\b", re.IGNORECASE)
PRINT_SEARCH = (
    f'filetype:bitmap filew:>{UHD[0] - 1} fileh:>{UHD[1] - 1} incategory:"CC-PD-Mark|CC-Zero"'
    f' incategory:"{"|".join(UKIYO_ROOTS)}"'
)
# A listed painter's category holds little itself: their works are in its subcategories.
ARTIST_SEARCH = f'filetype:bitmap filew:>{UHD[0] - 1} fileh:>{UHD[1] - 1} deepcategory:"{{}}"'
# For a listed painter, a file declared as theirs, or taken with their camera, is what is expected.
OWN_MARKS = {"self-published", "taken with"}
PHOTO_POOLS = ("Featured pictures on Wikimedia Commons", "Quality images", "Photographs by Carol M. Highsmith")
PHOTO_SEARCH = (
    f"filetype:bitmap filew:>{ceil(UHD[0] / MAX_UPSCALE) - 1} fileh:>{ceil(UHD[1] / MAX_UPSCALE) - 1}"
    " haswbstatement:P275=Q6938433|P6216=Q19652"  # CC0 licence, or public domain
    f' incategory:"{"|".join(PHOTO_POOLS)}"'
)
PHOTO_MIMES = {"image/jpeg", "image/tiff"}  # the pools' PNG files are mostly not photographs
# The pools also hold paintings, posters, maps and the like.
NOT_A_PHOTOGRAPH = re.compile(
    r"\b(2D work|paintings|drawings|prints|engravings|etchings|lithographs|woodcuts|posters|maps|manuscripts"
    r"|cartoons|caricatures|diagrams|illustrations|renderings|computer[ -]generated)\b",
    re.IGNORECASE,
)
# What a file "depicts" (P180), for the Wikidata items the content filter should know about.
DEPICTED = {
    "Q10791": "nudity", "Q198": "war", "Q178561": "battle", "Q124490": "violence", "Q132821": "murder",
    "Q48422": "corpse",
}
SPACING = 1.0  # seconds between two API calls
CACHE_SECONDS, CACHE_ENTRIES = 3600, 200
MORE_CATEGORIES = 5  # further answers read when a page's categories do not fit in one
THUMBNAIL_NAME_BYTES = 160  # a longer file name is replaced in its thumbnails' addresses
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
# For a print: the same, but "prints", "woodcuts" and "drawings" are what is wanted.
UNWANTED_PRINT = re.compile(UNWANTED.pattern.replace("|drawings|prints|engravings|etchings|lithographs|woodcuts|posters", "|posters"),
                            re.IGNORECASE)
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
# The forms of a photograph's date we read; any other one leaves its era unknown.
_MONTH = "(?:January|February|March|April|May|June|July|August|September|October|November|December)"
DATE = re.compile(
    rf"(?:Taken (?:on|in) )?(?:(\d{{4}})(?:-\d\d(?:-\d\d(?: \d\d:\d\d(?::\d\d)?)?)?)?|(?:(?:\d\d? )?{_MONTH} )(\d{{4}}))"
    r"(?:, \d\d:\d\d(?::\d\d)?)?(?P<exif> \(according to Exif data\))?"
)
BETWEEN = re.compile(r"between (\d{4}) and (\d{4})", re.IGNORECASE)
DIGITAL = 1990  # a camera's data cannot date a picture before this
# Names and categories of old pictures, whose modern date would be that of a scan or an upload.
OLD_PICTURE = re.compile(
    r"\b(1[89]\d0s|18\d\d|19[0-4]\d) photo(graph)?s\b"
    r"|\bphoto(graph)?s (taken )?(in|from) (the )?(18\d\d|19[0-4]\d)"
    r"|\b(histori(c|cal) (photo(graph)?s|images)|daguerreotypes|ambrotypes|tintypes|autochromes"
    r"|glass (plate )?negatives|scan(s|ned))\b",
    re.IGNORECASE,
)
_cache: dict = {}
_lock = threading.Lock()
_next_call = 0.0  # when the next API call may start
_slow = threading.local()  # of the thread that fills the local catalogue: see slowly()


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


def _licence(meta, categories, licences=LICENCES):
    """Our licence code and label; refused unless every field about the rights is present and agrees."""
    known = licences.get(meta.get("License"))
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
    categories += [row["title"].removeprefix("Category:") for row in page.get("categories", [])]
    for rank, (values, category) in enumerate(MARKS):
        if values & assessments or any(category.search(text) for text in categories):
            return rank
    return len(MARKS)


def _subjects(categories):
    if not any(DEPICTS.search(text) for text in categories):
        return []
    return [text for text in categories if not LICENCE_MARK.match(text)]


def _listed(page):
    """The listed artist whose file this is: one of those chosen, or uploaded by their account, in their
    category."""
    user = page["imageinfo"][0].get("user")
    categories = [text.casefold() for text in _metadata(page).get("Categories", "").split("|")]
    for artist in ARTISTS:
        if "pages" in artist:
            if page["pageid"] in artist["pages"]:
                return artist
        elif user == artist["account"] and any(text.endswith(artist["category"].casefold()) for text in categories):
            return artist
    return None


def _work_type(artist):
    """A chosen file is an illustration unless its artist's entry says otherwise."""
    return artist.get("work_type", "illustration" if "pages" in artist else "painting")


def _by_listed_artist(page, artist):
    """A painting published by its painter or with a verified permission, or a chosen illustration: a 4K landscape
    of theirs alone, under one of their listed licences."""
    info = page["imageinfo"][0]
    meta = _metadata(page)
    categories = meta.get("Categories", "").split("|")
    name = page["title"].removeprefix("File:").rsplit(".", 1)[0]
    texts = [name, *categories]
    if page["pageid"] in artist.get("excluded_pages", ()) or any(
        word.casefold() in text.casefold() for word in artist.get("shared_work_words", ()) for text in texts
    ):
        raise ValueError("This work was made with another artist")
    admitted = {code: value for code, value in {**LICENCES, **ATTRIBUTION}.items() if code in artist["licences"]}
    # A CC BY file carries the category of its licence: that one is no doubt. A share-alike file is often also
    # offered under the GFDL: no doubt either, its Creative Commons licence stands.
    declared = meta.get("License", "") if meta.get("License") in ATTRIBUTION else ""
    expected = {declared, "gfdl"} if declared.startswith("cc-by-sa") else {declared}
    licence, label = _licence(meta, [text for text in categories if text.casefold() not in expected], admitted)
    if (
        _plain(meta.get("Artist", "")) not in artist["authors"]
        # A chosen file is known by its number and, for some artists, its source; any other by its "paintings"
        # categories.
        or "pages" not in artist and not any(PAINTING.search(text) for text in categories)
        or not _plain(meta.get("Credit", "")).startswith(artist.get("source", ""))
        or artist.get("vrt") and VRT not in categories
        or any(mark[0].casefold() not in OWN_MARKS for text in texts for mark in UNWANTED.finditer(text))
        or any(FLAWED.search(text) for text in categories)
        or not _plain(meta.get("Credit", ""))  # unknown origin
    ):
        raise ValueError("This image is not a clean work of its listed artist")
    if any(MUSEUM_COPY.search(text) for text in [*categories, meta.get("Credit", "")]):
        raise ValueError("This work is offered by its own museum")
    if info["mime"] not in MIMES or info["width"] < UHD[0] or info["height"] < UHD[1]:
        raise ValueError("This artwork has no 4K image available")
    if info["width"] <= info["height"]:
        raise ValueError("This painting is not a landscape")
    subjects = [artist["subject"], *(text for text in categories if text and not LICENCE_MARK.match(text))]
    item = _painting(page, meta, licence, label, subjects)
    item["work_type"] = _work_type(artist)
    credit = f"{artist['name']} · " if meta["License"] in ATTRIBUTION else ""
    return {**item, "artist": artist["name"], "rights": credit + item["rights"]}


def _painting(page, meta, licence, label, subjects):
    info = page["imageinfo"][0]
    rendering = _url(info["thumburl"], IMAGE_HOSTS)
    thumb = _small(rendering) if "/thumb/" in rendering else _small_of(rendering)
    return _item(
        page, meta, licence, label, "painting", subjects, _image(info, rendering), thumb,
        (info["width"], info["height"]),
    )


def _candidate(page):
    if artist := _listed(page):
        return _by_listed_artist(page, artist)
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
    return _painting(page, meta, licence, label, _subjects(categories))


def _print(page):
    """A Japanese woodblock print: a file in the ukiyo-e categories, from a known source, in 4K."""
    info = page["imageinfo"][0]
    meta = _metadata(page)
    categories = meta.get("Categories", "").split("|")
    licence, label = _licence(meta, categories)
    name = page["title"].removeprefix("File:").rsplit(".", 1)[0]
    credit = meta.get("Credit", "")
    source = _plain(credit)
    if (
        not any(UKIYO.search(text) for text in categories)
        or any(UNWANTED_PRINT.search(text) for text in [*categories, name])
        or any(FLAWED.search(text) for text in categories)
        or not source
        or OWN_WORK.search(source)
    ):
        raise ValueError("This image is not a clean reproduction of a Japanese print")
    if any(MUSEUM_COPY.search(text) for text in [*categories, credit]):
        raise ValueError("This work is offered by its own museum")
    if info["mime"] not in MIMES or info["width"] < UHD[0] or info["height"] < UHD[1]:
        raise ValueError("This artwork has no 4K image available")
    rendering = _url(info["thumburl"], IMAGE_HOSTS)
    subjects = [JAPANESE_PRINT, *(text for text in categories if text and not LICENCE_MARK.match(text))]
    return _item(
        page, meta, licence, label, "print", subjects, _image(info, rendering), _small(rendering),
        (info["width"], info["height"]),
    )


def _small(rendering):
    """The thumbnail's address, from that of the 3840 px rendering."""
    return re.sub(rf"/((?:lossy-page1-)?){RENDERING}px-", rf"/\g<1>{THUMBNAIL}px-", rendering)


def _small_of(original):
    """The thumbnail's address from the original's, for a file no wider than the rendering: the API then gives
    the original in its place."""
    name = original.rsplit("/", 1)[1]
    short = "thumbnail.jpg" if len(unquote(name).encode()) > THUMBNAIL_NAME_BYTES else name
    thumb = original.replace("/wikipedia/commons/", "/wikipedia/commons/thumb/", 1)
    return f"{thumb}/{THUMBNAIL}px-{short}"


def _photo_image(info):
    """The image to import, its thumbnail and its size: the 3840 px rendering, or the original of a JPEG
    that is no wider or whose rendering is too low for 4K."""
    rendering, original = _url(info["thumburl"], IMAGE_HOSTS), _url(info["url"], IMAGE_HOSTS)
    size = (info["thumbwidth"], info["thumbheight"])
    tiff = info["mime"] == "image/tiff"
    # For a narrow file the API announces 3840 px, but gives the original or, for a TIFF, a 1920 px rendering.
    wanted = f"/lossy-page1-{RENDERING}px-" if tiff else f"/{RENDERING}px-"
    if wanted in rendering and rendering.lower().endswith((".jpg", ".jpeg")) and covers_4k(*size):
        return rendering, _small(rendering), size
    size = (info["width"], info["height"])
    if tiff or info["size"] > IMPORT_BYTES or size[0] * size[1] > IMPORT_PIXELS:
        raise ValueError("This image is too large to import in 4K")
    if "/thumb/" in rendering:
        return original, _small(rendering), size
    return original, _small_of(original), size


def _photograph(page, depicted=()):
    info = page["imageinfo"][0]
    meta = _metadata(page)
    # The metadata's categories leave out most hidden ones, the pools among them.
    listed = {row["title"].removeprefix("Category:"): bool(row.get("hidden")) for row in page["categories"]}
    categories = list(dict.fromkeys([*listed, *meta["Categories"].split("|")]))
    licence, label = _licence(meta, categories)
    credit = meta.get("Credit", "")
    if (
        not set(PHOTO_POOLS) & set(listed)
        or any(NOT_A_PHOTOGRAPH.search(text) for text in categories)
        or not _plain(credit)  # unknown origin
    ):
        raise ValueError("This file is not a photograph of the selected pools")
    if MUSEUM_COPY.search(credit):  # not in categories: a museum's building is a fine subject
        raise ValueError("This work is offered by its own museum")
    if info["mime"] not in PHOTO_MIMES or not covers_4k(info["width"], info["height"]):
        raise ValueError("This artwork has no 4K image available")
    if info["width"] <= info["height"]:
        raise ValueError("This photograph is not a landscape")
    image, thumb, size = _photo_image(info)
    topics = [name for name, hidden in listed.items() if not hidden and not LICENCE_MARK.match(name)]
    rest = [name for name in listed if not LICENCE_MARK.match(name)]
    # Hidden categories are mostly upkeep: alone, they do not tell what the picture shows.
    subjects = list(dict.fromkeys([*topics, *rest, *depicted])) if topics or depicted else []
    item = _item(page, meta, licence, label, "photograph", subjects, image, thumb, size)
    name = page["title"].removeprefix("File:")
    return {**item, "era": _era(item["year"], [name, *categories])}


def _era(taken, texts):
    """The era of a photograph from its date and, against a scan's date, from its name and categories."""
    between, single = BETWEEN.fullmatch(taken), DATE.fullmatch(taken)
    if between:
        first, last = between.groups()
    elif single:
        first = last = single[1] or single[2]
        if single["exif"] and int(first) < DIGITAL:
            return None
    else:
        return None
    era = photo_era("photograph", first, last)
    if era == "modern" and any(OLD_PICTURE.search(text) for text in texts):
        return None
    return era


def _item(page, meta, licence, label, work_type, subjects, image, thumb, size):
    name = page["title"].removeprefix("File:").rsplit(".", 1)[0]
    return {
        "source": "commons",
        "source_id": str(positive_id(page["pageid"])),
        "title": _plain(meta.get("ObjectName", ""), english=True) or name[:300],
        "artist": _plain(meta.get("Artist", "")) or "Unknown artist",
        "year": _plain(meta.get("DateTimeOriginal", "")),
        "work_type": work_type,
        "era": None,  # only a photograph has one
        "subjects": subjects,
        "image": image,
        "thumb": thumb,
        "source_url": _url(page["imageinfo"][0]["descriptionurl"], {"commons.wikimedia.org"}),
        "license": licence,
        "rights": f"{label} · {NAME}",
        **pixels(*size),
    }


def clear_cache():
    global _next_call
    with _lock:
        _cache.clear()
        _next_call = 0.0


def _wait_turn():
    """Keep SPACING seconds between the starts of two calls, whichever threads make them."""
    global _next_call
    with _lock:
        now = monotonic()
        start = max(now, _next_call)
        _next_call = start + SPACING
    if start > now:
        sleep(start - now)


@contextmanager
def slowly(wait):
    """Call ``wait()`` before each API call this thread makes. A long listing spaces its calls there, so
    that the searches of other threads never wait for it."""
    _slow.wait = wait
    try:
        yield
    finally:
        del _slow.wait


def _get(params, *, cached):
    """One API call. Only good answers are kept."""
    url = f"{API}?{urlencode(params)}"
    if cached:
        with _lock:
            hit = _cache.get(url)
        if hit and hit[0] > monotonic():
            return hit[1]
    getattr(_slow, "wait", lambda: None)()
    _wait_turn()
    raw = get_json(url, hosts=HOSTS)
    if "error" in raw:
        raise FetchError("Wikimedia Commons refused the request")
    if cached:
        with _lock:
            _cache.pop(url, None)
            while len(_cache) >= CACHE_ENTRIES:
                del _cache[next(iter(_cache))]  # the oldest entry
            _cache[url] = (monotonic() + CACHE_SECONDS, raw)
    return raw


def _query(*, cached=False, categories=False, **params):
    """Files with their information and, if asked, all their categories."""
    params = {
        "action": "query",
        "format": "json",
        "formatversion": 2,
        "prop": "imageinfo|categories" if categories else "imageinfo",
        "iiprop": "url|size|mime|extmetadata|user",
        "iiurlwidth": RENDERING,
        "iiextmetadatalanguage": "en",
        "iiextmetadatafilter": "|".join((
            "License", "LicenseShortName", "Copyrighted", "Restrictions", "NonFree",
            "ObjectName", "Artist", "DateTimeOriginal", "Credit", "Categories", "Assessments",
        )),
        "uselang": "en",
        **({"cllimit": "max", "clprop": "hidden"} if categories else {}),
        **params,
    }
    raw = _get(params, cached=cached)
    if "clcontinue" not in raw.get("continue", {}):
        return raw
    pages = {}
    for _ in range(MORE_CATEGORIES + 1):
        for row in raw.get("query", {}).get("pages", []):
            kept = pages.setdefault(row["pageid"], {**row, "categories": []})
            kept["categories"] += row.get("categories", [])
        following = raw.get("continue", {})
        if "clcontinue" not in following:
            return {**raw, "query": {"pages": list(pages.values())}}
        raw = _get({**params, **following}, cached=cached)
    raise FetchError("Wikimedia Commons sent too many categories")


def _depicted(ids, *, cached=False):
    """For each file, the words of the sensitive things its structured data says it depicts."""
    if not ids:
        return {}
    entities = "|".join(f"M{object_id}" for object_id in ids)
    raw = _get({"action": "wbgetentities", "format": "json", "ids": entities, "props": "claims"}, cached=cached)
    found = {}
    for key, entity in raw.get("entities", {}).items():
        claims = (entity.get("statements") or {}).get("P180", [])  # an empty list when there is none
        items = [claim.get("mainsnak", {}).get("datavalue", {}).get("value", {}).get("id") for claim in claims]
        found[key.removeprefix("M")] = [DEPICTED[item] for item in items if item in DEPICTED]
    return found


def artwork(object_id):
    """A fresh record, checked again: a painting if it is declared a reproduction, else a photograph."""
    object_id = positive_id(object_id)
    pages = _query(categories=True, pageids=object_id).get("query", {}).get("pages", [])
    try:
        page = pages[0]
        categories = _metadata(page).get("Categories", "").split("|")
        if _listed(page):
            item = _candidate(page)
            _wait_turn()  # its download follows: keep it apart from the call just made
            return item
        if any(UKIYO.search(text) for text in categories):
            return _print(page)
        if REPRODUCTION in categories:
            return _candidate(page)
        item = _photograph(page)  # refused before asking more
        return _photograph(page, _depicted([item["source_id"]]).get(item["source_id"], []))
    except (KeyError, IndexError, TypeError):
        raise ValueError("This artwork has no public-domain image available") from None


def _widths(kind, low, high):
    return f"{PHOTO_SEARCH if kind == 'photograph' else SEARCH} filew:{low},{high}"


def count(kind, low, high):
    """How many files of this type are between two widths. The API never lists more than 10,000 of a search."""
    raw = _get({
        "action": "query", "format": "json", "formatversion": 2, "list": "search", "srnamespace": 6,
        "srlimit": 1, "srinfo": "totalhits", "srprop": "", "srsearch": _widths(kind, low, high),
    }, cached=False)
    return int(raw["query"]["searchinfo"]["totalhits"])


def browse(kind, low, high, offset, limit):
    """Works of this type between two widths, oldest file first, for the local catalogue: (works, whether
    there are more). Each work is a candidate with ``highlight`` and ``categories``, all those of the file."""
    photographs = kind == "photograph"
    raw = _query(
        categories=photographs, generator="search", gsrnamespace=6, gsrsearch=_widths(kind, low, high),
        gsrlimit=limit, gsroffset=offset, gsrsort="create_timestamp_asc",
    )
    read, found = _photograph if photographs else _candidate, []
    for row in raw.get("query", {}).get("pages", []):
        try:
            found.append((row, read(row)))
        except (ValueError, KeyError, IndexError, TypeError):
            continue
    if photographs:
        depicted = _depicted([item["source_id"] for _, item in found])
        found = [(row, _photograph(row, depicted.get(item["source_id"], []))) for row, item in found]
    works = [
        {**item, "highlight": _rank(row) == 0, "categories": _metadata(row).get("Categories", "").split("|")}
        for row, item in found
    ]
    return works, "gsroffset" in raw.get("continue", {})


def _chosen(words, work_type):
    """The chosen files of this type (any, if None) whose names, categories or subject have every word, or a word
    it begins."""
    ids = [
        str(number)
        for artist in ARTISTS
        if work_type in (None, _work_type(artist))
        for number in artist.get("pages", ())
    ]
    wanted = re.findall(r"\w+", words.casefold())
    if not ids or not wanted:
        return []
    found = []
    rows = []
    for start in range(0, len(ids), PAGE_IDS):
        answer = _query(cached=True, pageids="|".join(ids[start : start + PAGE_IDS]))
        rows += answer.get("query", {}).get("pages", [])
    for row in rows:
        try:
            item = _candidate(row)
        except (ValueError, KeyError, IndexError, TypeError):
            continue
        texts = [row["title"], item["title"], item["artist"], *item["subjects"]]
        known = re.findall(r"\w+", " ".join(texts).casefold())
        if all(any(text.startswith(word) for text in known) for word in wanted):
            found.append((row, item))
    return found


def search(criteria: Criteria, cursor: int | None = None):
    """Paintings, or photographs when the criteria ask for them; those are all landscapes. Illustrations are
    those chosen in the list, which also holds chosen paintings."""
    words = criteria.query.replace('"', " ").strip()  # a quote could swallow the filters
    photographs = criteria.work_type == "photograph"
    prints = criteria.work_type == "print"
    if not words or (photographs and criteria.orientation == "portrait"):
        return [], None
    page = cursor or 1
    illustrations = criteria.work_type == "illustration"
    searches = [] if illustrations else [f"{PHOTO_SEARCH if photographs else PRINT_SEARCH if prints else SEARCH} {words}"]
    # The listed painters' works are paintings, all shown in landscape, that the general search does not find.
    if criteria.work_type in (None, "painting") and criteria.orientation != "portrait":
        searches += [
            f"{ARTIST_SEARCH.format(artist['category'])} {words}" for artist in ARTISTS if "category" in artist
        ]
    read = _photograph if photographs else _print if prints else _candidate
    found, seen, more = [], set(), False
    for text in searches:
        raw = _query(
            cached=True,
            categories=photographs,
            generator="search",
            gsrnamespace=6,  # files
            gsrsearch=text,
            gsrlimit=LIMIT,
            gsroffset=(page - 1) * LIMIT,
        )
        more = more or "gsroffset" in raw.get("continue", {})
        # The API lists pages by ID; `index` is their rank in the search.
        for row in sorted(raw.get("query", {}).get("pages", []), key=lambda row: row.get("index", 0)):
            try:
                item = read(row)
            except (ValueError, KeyError, IndexError, TypeError):
                continue
            if item["source_id"] in seen:
                continue
            if not criteria.artist or all(word in item["artist"].casefold() for word in words.casefold().split()):
                seen.add(item["source_id"])
                found.append((_rank(row), row, item))
    if criteria.work_type in (None, "painting", "illustration") and criteria.orientation != "portrait":
        chosen = [
            (row, item)
            for row, item in _chosen(words, criteria.work_type)
            if not criteria.artist or all(word in item["artist"].casefold() for word in words.casefold().split())
        ]
        more = more or len(chosen) > page * LIMIT
        found += [(_rank(row), row, item) for row, item in chosen[(page - 1) * LIMIT : page * LIMIT]]
    if photographs:
        depicted = _depicted([item["source_id"] for _, _, item in found], cached=True)
        found = [(rank, row, _photograph(row, depicted.get(item["source_id"], []))) for rank, row, item in found]
    items = [item for _, _, item in sorted(found, key=lambda entry: entry[0])]  # quality marks first
    return items, page + 1 if more else None
