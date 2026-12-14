"""NASA Image and Video Library: photographs credited to NASA alone, in 4K landscape.

NASA's own works are generally not subject to copyright in the United States, but the library also
holds images of ESA, companies, universities and private people. So every credit, in the search record
and in the file's metadata, must name NASA, one of its centres, or a photographer marked as NASA's.
When in doubt, an image is left out. Renderings, charts, mosaics, indoor and event photographs, old
film and defects are known only from the texts: the picture itself is not examined, apart from its
size and colour mode, read at the start of the ``~orig`` file. NASA publishes no quality mark.

A candidate also has ``subjects``, NASA's keywords, for the content filter.
"""

from __future__ import annotations

import http.client
import io
import re
from urllib.parse import quote, unquote, urlencode, urlsplit

from PIL import Image

from ..network import FetchError, fetch, get_json
from .base import LIMIT, Criteria, covers_4k, photo_era, resolve

NAME = "NASA"
TEST_QUERY = "launch"  # "landscape" finds no photograph this adapter keeps
COLLECTION_URL = "https://images.nasa.gov/"
API = "https://images-api.nasa.gov/search"
ASSETS = "images-assets.nasa.gov"
HOSTS = {"images-api.nasa.gov", ASSETS}
THUMB_HOSTS = {ASSETS}
FILTERS = frozenset({"work_type", "orientation", "uhd"})  # only 4K landscape photographs come out
OFFERS = ("photograph",)
OFFERS_4K = True
UNAVAILABLE = None
HEADER_BYTES = 256 * 1024
IMPORT_BYTES, IMPORT_PIXELS = 25_000_000, 40_000_000  # what the download and the library accept
FIRST_YEAR = 2000  # earlier images are mostly film scans, with frames, reseau marks and faded colours
NASA_ID = re.compile(r"\w[\w .~()\-]{0,199}")

# Credits. JPL is NASA's centre run by Caltech, and "JPL-Caltech" is its usual credit.
CENTRES = {"ARC", "AFRC", "GRC", "GSFC", "HQ", "JPL", "JSC", "KSC", "LARC", "LRC", "MAF", "MSFC", "SSC"}
ENTITIES = {
    "nasa", "jpl", "jpl-caltech", "jet propulsion laboratory", "gsfc", "goddard", "goddard space flight center",
    "jsc", "johnson", "johnson space center", "ksc", "kennedy", "kennedy space center", "msfc", "marshall",
    "marshall space flight center", "arc", "ames", "ames research center", "grc", "glenn research center",
    "larc", "langley research center", "afrc", "armstrong flight research center", "stennis space center",
    "headquarters", "hq",
}
# Never NASA, even beside its name.
THIRD_PARTY = re.compile(
    r"©|\(c\)|copyright|courtesy|\b(esa|eso|jaxa|csa|cnes|isro|roscosmos|noaa|usgs|stsci|cxc|aura|nrao"
    r"|spacex|ula|boeing|lockheed|northrop|blue origin|launch alliance|universit\w*|univ|institut\w*"
    r"|college|observator\w*|team|amateur|museum|foundation|visitor|inc|llc|corp\w*)\b",
    re.IGNORECASE,
)
PERSON = re.compile(r"[^\W\d_][^\W\d_.'’()\-]*\.?(?:[ \-]+\(?[^\W\d_][^\W\d_'’\-]*[.)]?){1,3}")
SEPARATORS = re.compile(r"[/,;&|]|\s-\s|\s{2,}|\band\b|\bNASA-(?=[A-Z])", re.IGNORECASE)
PHOTOGRAPHER_FIELDS = ("AVAIL:Photographer", "EXIF:Artist", "IPTC:By-line", "XMP:Creator")
CREDIT_FIELDS = ("AVAIL:SecondaryCreator", "AVAIL:Creator", "XMP:Credit", "IPTC:Credit", "XMP:Source", "IPTC:Source")
NOTICE_FIELDS = ("AVAIL:Copyright", "EXIF:Copyright", "IPTC:CopyrightNotice", "XMP:Rights")
NOTHING = {"", "none", "n/a", "digital", "digital still image", "still image"}
NASA_NOTICE = re.compile(
    r"(for pao/released imagery only: )?for copyright and restrictions,? refer to "
    r"https?://www\.nasa\.gov/multimedia/ ?guidelines\S*",
    re.IGNORECASE,
)
RELEASED = {"", "pao approved for release", "for public release", "released to public"}
# In a description, a credit is read after "Credit:", "Credit -" or "Credit NASA", and a processing
# attribution after "processing by", "processing:" and the like. What follows must be a NASA credit.
CREDIT_WORD = re.compile(r"\bcredit(s|ed)?\b", re.IGNORECASE)
CREDIT_LEAD = re.compile(r"\s*(:|[-–—]|(?=\(?NASA\b))\s*")
PROCESSING = re.compile(
    r"(?i:\b(re)?(process(ed|ing)|enhance(d|ment)|edit(ed|ing)|colou?ri[sz](ed|ation))\b)"
    r"(?:[^.:\n]{0,30}?(?:(?i:\bby\b)|:|\s[-–—])\s*|\s+(?=[A-Z]))(?:the\s+)?"
)
CREDIT_END = re.compile(r"\n|\s{2,}|\.(\s|$)|--|<|#")
GOES_ON = re.compile(r"[\s.]*([/,;&+|]|and\b)")  # more names after what ended a credit
DESCRIPTION_THIRD_PARTY = re.compile(
    r"©|(?i:copyright|courtesy|european space agency|\b(photo(graph)?|image)( taken)? by\b(?! (the )?nasa))|\bESA\b"
    r"|(?i:photographed|taken|captured|shot) by (?!NASA)[A-Z][\w'’\-]*\.? [A-Z]"  # a person's name
)

# Quality and content, from the texts.
NOT_A_PHOTOGRAPH = re.compile(  # searched everywhere, the description included
    r"\b(artist['’]?s?['’]? (concept|impression|rendering|rendition|view)|illustrat\w+|rendering|infographic"
    r"|diagram|animation|computer[ -]generated|simulated (image|view)|annotated|anaglyph|false[ -]colou?r"
    r"|mosaic|composite|montage|collage|black[ -]and[ -]white|blurr?(y|ed)|out of focus|overexposed|underexposed)\b",
    re.IGNORECASE,
)
UNWANTED = re.compile(  # searched in the title and keywords: descriptions are too talkative
    r"\b(concepts?|artwork|graphics?|charts?|graphs?|maps?|posters?|logos?|patch|insignia|labell?ed|figures?"
    r"|comparison|panoram\w+|stereo|3-?d|scan(s|ned)?|sketch|drawing|models?|mock-?up"
    r"|two|three|four|five|six"  # a counted title often heads a plate of several views
    r"|simulation|portraits?|group photo|crew photo|press|conference|briefing|ceremony|meeting|event|visitors?"
    r"|exhibit\w*|hall of fame|awards?|panel discussion|town hall|interview|speaks|remarks|tour|students?"
    r"|challenge|employees|engineers?|technicians?|workers|team|administrator|selection|class|social media"
    r"|facility|building|clean ?room|(?<!science )(?<!propulsion )laboratory|control center|firing room|lcc"
    r"|inside|interior|damaged?|archiv\w+|histor\w+|apollo|gemini|skylab|project mercury)\b",
    re.IGNORECASE,
)
OLD_DATE = re.compile(r"\(\d{1,2} [A-Za-z]+\.? 19\d\d\)")  # the film era's captions


def _values(record, keys):
    """The filled values of these fields."""
    for key in keys:
        value = record.get(key)
        for item in value if isinstance(value, list) else [value]:
            text = str(item if item is not None else "").strip()
            if text.casefold() not in NOTHING:
                yield text


def _parts(credit):
    """The NASA entities of a credit, and everything else in it."""
    entities, others = [], []
    credit = re.sub(r"\bNASA(['’]s)?\s+(?=\w)", "NASA/", credit.strip().strip("().").strip(), flags=re.IGNORECASE)
    for part in SEPARATORS.split(credit):
        part = " ".join((part or "").split())
        if part:
            (entities if part.casefold() in ENTITIES else others).append(part)
    # "NASA-JSC" splits on its prefix, which still marks the credit as NASA's.
    if re.search(r"\bNASA-[A-Z]", credit):
        entities.append("NASA")
    return entities, others


def _described(description):
    """The credits and processing attributions written in a description. Refused when one cannot be read."""
    starts = []
    for word in CREDIT_WORD.finditer(description):
        lead = CREDIT_LEAD.match(description, word.end())
        if not lead or word[1] == "ed":
            raise ValueError("This image has an unclear credit")
        starts.append(lead.end())
    starts += [match.end() for match in PROCESSING.finditer(description)]
    found = []
    for start in starts:
        tail = description[start:].lstrip()
        end = re.compile(r"\)").search(tail) if tail.startswith("(") else CREDIT_END.search(tail)
        if end and GOES_ON.match(tail, end.end()):
            raise ValueError("This image has an unclear credit")
        found.append(tail[: end.start()].lstrip("(") if end else tail)
    return found


def _credits(photographers, others, description):
    """The photographer, or "NASA". Refused unless somebody is credited and every credit is NASA's."""
    credits = [*photographers, *others, *_described(description)]
    if any(THIRD_PARTY.search(credit) for credit in credits) or DESCRIPTION_THIRD_PARTY.search(description):
        raise ValueError("This image is credited to a third party")
    names = set()  # people a photographer field marks as NASA's
    for credit in photographers:
        entities, people = _parts(credit)
        if entities:
            names.update(name.casefold() for name in people if PERSON.fullmatch(name))
    marked = False
    for credit in credits:
        entities, people = _parts(credit)
        if not (entities or people) or any(name.casefold() not in names for name in people):
            raise ValueError("This image is not credited to NASA alone")
        marked = marked or bool(entities)
    if not marked:
        raise ValueError("This image has no NASA credit")
    return next(iter(photographers), "NASA")


def _record(row):
    """The search record, its subjects and its two addresses, after every check that needs no request."""
    data = row["data"][0]
    nasa_id, title = str(data["nasa_id"]), str(data.get("title") or "").strip()
    description = str(data.get("description") or "")
    raw = data.get("keywords") or []
    subjects = list(dict.fromkeys(
        word.strip() for value in raw for word in re.split(r"[,;]", str(value)) if word.strip()
    ))
    year = str(data.get("date_created") or "")[:4]
    if not NASA_ID.fullmatch(nasa_id) or data.get("media_type") != "image" or data.get("center") not in CENTRES:
        raise ValueError("This is not a NASA image")
    if (
        not title
        or not subjects  # its content cannot be filtered
        or not year.isdigit()
        or int(year) < FIRST_YEAR
        or OLD_DATE.search(description)
        or any(NOT_A_PHOTOGRAPH.search(text) for text in (title, description, *subjects))
        or any(UNWANTED.search(text) for text in (title, *subjects))
    ):
        raise ValueError("This image is not clearly a good photograph")
    links = {link.get("rel"): link for link in row["links"]}
    preview = links["preview"]
    if not preview["width"] > preview["height"]:
        raise ValueError("This image is not a landscape")
    original = _address(links["canonical"]["href"], r"~orig\.(jpe?g|png)")
    return data, nasa_id, title, subjects, year, original, _address(preview["href"], r"~\w+\.(jpe?g|png)")


def _address(href, ending):
    """An https address of NASA's file server, safely quoted."""
    parts = urlsplit(href)
    if parts.scheme not in ("http", "https") or parts.netloc != ASSETS or not re.search(ending + "$", parts.path, re.I):
        raise ValueError("This image has no approved NASA address")
    return f"https://{ASSETS}{quote(unquote(parts.path), safe='/~')}"


def _metadata(nasa_id):
    try:
        return get_json(f"https://{ASSETS}/image/{quote(nasa_id)}/metadata.json", hosts=HOSTS)
    except FetchError as error:
        if error.status in (403, 404):
            raise ValueError("This image has no metadata") from None
        raise


def _bytes(text):
    """The file size ExifTool wrote, such as "1009 KiB" or "3.7 MB"; 1024-based, to err on the high side."""
    match = re.fullmatch(r"([\d.]+) (bytes|kB|KB|KiB|MB|MiB)", str(text))
    if not match:
        raise ValueError("The size of this file is unknown")
    return float(match[1]) * {"b": 1, "k": 1024, "m": 1024**2}[match[2][0].lower()]


def _size(url):
    """Pixel size, as displayed, of a colour original, read from the start of the file."""
    try:
        head = fetch(url, hosts=HOSTS, first=HEADER_BYTES)
        with Image.open(io.BytesIO(head)) as image:
            width, height = image.size
            mode = image.mode
            if image.getexif().get(0x0112) in (5, 6, 7, 8):  # stored sideways
                width, height = height, width
    except FetchError:
        raise
    except (OSError, SyntaxError, http.client.HTTPException, Image.DecompressionBombError):
        raise ValueError("The size of this image cannot be read") from None
    if mode != "RGB" or width <= height or not covers_4k(width, height) or width * height > IMPORT_PIXELS:
        raise ValueError("This image has no colour 4K landscape original that can be imported")
    return width, height


def _candidate(row):
    try:
        data, nasa_id, title, subjects, year, original, thumb = _record(row)
        photographers = list(_values(data, ["photographer"]))
        others = list(_values(data, ["secondary_creator"]))
        description = str(data.get("description") or "")
        _credits(photographers or ["NASA"], others, "")  # spares requests for an obvious third party
        meta = _metadata(nasa_id)
        photographers += _values(meta, PHOTOGRAPHER_FIELDS)
        others += _values(meta, CREDIT_FIELDS)
        for notice in _values(meta, NOTICE_FIELDS):
            if not NASA_NOTICE.fullmatch(notice):
                others.append(notice)  # then it must be a NASA credit
        if str(meta.get("XMP:UsageTerms") or "").strip().casefold() not in RELEASED:
            raise ValueError("This image has terms of use of its own")
        artist = _credits(photographers, others, description)[:300]
        if _bytes(meta.get("File:FileSize")) > IMPORT_BYTES:
            raise ValueError("This file is too large to import")
        width, height = _size(original)
    except (KeyError, IndexError, TypeError, AttributeError):
        raise ValueError("This image has incomplete records") from None
    return {
        "source": "nasa",
        "source_id": nasa_id,
        "title": title[:300],
        "artist": artist,
        "year": year,
        "work_type": "photograph",
        "era": photo_era("photograph", year, year),
        "subjects": subjects,
        "license": "PD",
        "rights": f"Credit: {artist} · NASA Image and Video Library (US government work)",
        "source_url": f"https://images.nasa.gov/details/{quote(nasa_id)}",
        "image": original,
        "thumb": thumb,
        "width": width,
        "height": height,
    }


def _rows(**params):
    return get_json(f"{API}?{urlencode(params)}", hosts=HOSTS)["collection"]


def artwork(object_id):
    object_id = str(object_id)
    if not NASA_ID.fullmatch(object_id):
        raise ValueError("Invalid NASA image ID")
    for row in _rows(nasa_id=object_id, media_type="image").get("items", []):
        if row.get("data", [{}])[0].get("nasa_id") == object_id:
            return _candidate(row)
    raise ValueError("This NASA image does not exist")


def search(criteria: Criteria, cursor: int | None = None):
    words = criteria.query.strip()
    begin, end = criteria.period()
    if (
        not words
        or criteria.work_type == "painting"
        or criteria.orientation == "portrait"
        or (end is not None and end < FIRST_YEAR)
    ):
        return [], None
    page = cursor or 1
    params = {"q": words, "media_type": "image", "page": page, "page_size": LIMIT}
    params["year_start"] = max(FIRST_YEAR, begin or FIRST_YEAR)
    if end is not None:
        params["year_end"] = end
    found = _rows(**params)
    items = resolve(found.get("items", [])[:LIMIT], _candidate)
    if criteria.artist:
        items = [item for item in items if all(word in item["artist"].casefold() for word in words.casefold().split())]
    return items, page + 1 if any(link.get("rel") == "next" for link in found.get("links", [])) else None
