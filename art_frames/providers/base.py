"""What every museum adapter shares.

An adapter is a module with NAME, COLLECTION_URL, HOSTS (the only hosts it may reach), FILTERS (the
criteria its museum's API applies itself, among "artist", "period", "work_type", "orientation" and "uhd"; the caller
checks the others on the candidates, and "era" always), OFFERS (the WORK_TYPES it has works of, for the filters to say), OFFERS_4K (False: its images never pass the 4K criterion, so a
"uhd" search returns nothing), UNAVAILABLE (why its works cannot be used right now, or None), ``search(criteria, cursor) -> (candidates, next_cursor)``
and ``artwork(object_id)``. TEST_QUERY is the word the household's Test button searches, where "landscape" does not
suit the collection. THUMB_HOSTS are the hosts its thumbnails come from: this server then fetches them for
the pages (see thumbnails), following THUMB_REDIRECTS redirects (none without it). An adapter without THUMB_HOSTS has
browsers load them itself, which the security policy of the pages must allow (Unsplash only: its API terms ask for it).

Museum adapters offer only public-domain and CC0 works. Commons also offers the CC BY and CC BY-SA works of the painters it
lists, whose ``rights`` name the painter and the licence. An image bank adds its own licence to LICENSES (Unsplash:
"UNSPLASH", Pexels: "PEXELS"), and its works say so in ``rights``, never "public domain".
An adapter that needs an API key sets NEEDS_KEY and KEY_URL (where to create one). The household saves the key
(keys.py); an adapter reads it there, and without it asks nothing: its search is empty, its ``artwork`` refuses,
and the searcher never asks it. An adapter may also have ``imported(item)``, called once its image is downloaded.
Searches and automatic imports pass candidates through the content filter (see content): a candidate without
subjects is left out there, as is one whose type, size or licence is unknown.

A candidate is a dict: source, source_id, title, artist, year, work_type (one of WORK_TYPES, or None for anything
else), era, license (one of LICENSES), rights, source_url, image, thumb, width, height, subjects. Subjects are the
source's keywords and subject terms, as a list of strings, for the content filter: empty when the source gives none.
Width and height are the pixel size of ``image``'s original (of the size asked, when the adapter asks the server for
a smaller one), or None when unknown.
A print (an estampe) has work_type "print"; a Japanese woodblock print also has the subject JAPANESE_PRINT.
Era tells an old photograph from a modern one (one of ERAS), from the date of the work, as photo_era() judges it:
None for other works, and when the date is unknown, unclear or on both sides of MODERN_FROM. A search for an era
leaves those out. Every adapter that offers photographs fills it.
A cursor is None for the first page, and None again when there is no further page.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date

from ..library import MAX_SIDE, Image
from ..network import FetchError

LIMIT = 12
LICENSES = frozenset({
    "CC0", "PD", "CC-BY-2.0", "CC-BY-3.0", "CC-BY-4.0", "CC-BY-SA-3.0", "CC-BY-SA-4.0", "UNSPLASH", "PEXELS",
})
WORK_TYPES = ("painting", "photograph", "illustration", "print")  # illustration: a plate or a drawing; print: an estampe
JAPANESE_PRINT = "Japan / ukiyo-e"  # the subject of a Japanese woodblock print, whatever its source
ERAS = ("old", "modern")  # of a photograph
MODERN_FROM = 1950  # the first year of a modern photograph
FIRST_PHOTOGRAPH = 1826  # an earlier date for a photograph is a mistake
UHD = (3840, 2160)
MAX_UPSCALE = 1.05
CATEGORIES = ("nudity", "violence")  # of sensitive content


@dataclass(frozen=True)
class ContentFilter:
    """The categories left out, chosen separately for paintings, photographs, illustrations and prints."""

    painting: frozenset = frozenset({"nudity"})
    photograph: frozenset = frozenset(CATEGORIES)
    illustration: frozenset = frozenset({"nudity"})  # as for paintings
    print: frozenset = frozenset({"nudity"})  # as for paintings (some ukiyo-e are erotic: shunga)

    def excluded(self, work_type):
        """Those of a work of this type; of any other or unknown type, those of both."""
        return getattr(self, work_type) if work_type in WORK_TYPES else self.painting | self.photograph


STRICT = ContentFilter()  # the default everywhere


@dataclass(frozen=True)
class Criteria:
    query: str
    artist: bool = False  # the query is an artist name
    date_begin: int | None = None
    date_end: int | None = None
    work_type: str | None = None  # one of WORK_TYPES; None: any work
    orientation: str | None = None  # "landscape" or "portrait"
    sizes: bool = False  # find width and height even when that costs extra requests
    uhd: bool = False  # only works that pass covers_4k() are wanted; implies sizes
    content: ContentFilter = STRICT  # applied by the caller, never by an adapter
    era: str | None = None  # one of ERAS: only photographs of that era; checked by the caller

    def __post_init__(self):
        if self.work_type is not None and self.work_type not in WORK_TYPES:
            raise ValueError("Unknown type of work")
        if self.era is not None:
            if self.era not in ERAS or self.work_type not in (None, "photograph"):
                raise ValueError("Unknown era of photographs")
            object.__setattr__(self, "work_type", "photograph")

    def period(self):
        """The first and last year to ask an API for: the period, narrowed to the era."""
        begin, end = self.date_begin, self.date_end
        if self.era == "old":
            begin = FIRST_PHOTOGRAPH if begin is None else max(begin, FIRST_PHOTOGRAPH)
            end = MODERN_FROM - 1 if end is None else min(end, MODERN_FROM - 1)
        elif self.era == "modern":
            begin = MODERN_FROM if begin is None else max(begin, MODERN_FROM)
        return begin, end


def covers_4k(width, height):
    """Whether an image fills 3840×2160 with at most 5 % enlargement. Unknown sizes do not."""
    return bool(width and height) and max(UHD[0] / width, UHD[1] / height) <= MAX_UPSCALE


def photo_era(work_type, first, last):
    """The era of a work made between these two years; None unless it is a photograph surely on one side."""
    try:
        first, last = int(first), int(last)
    except (TypeError, ValueError):
        return None
    if work_type != "photograph" or not FIRST_PHOTOGRAPH <= first <= last <= date.today().year:
        return None
    if last < MODERN_FROM:
        return "old"
    return "modern" if first >= MODERN_FROM else None


def import_size(width, height, max_area=None):
    """The pixel size to import: just enough to cover 3840×2160, never enlarged, within the server's and the
    library's limits. A shape too long for them (beyond about 1:1.5 upright or 3.7:1 wide) gets all they allow.
    """
    cover = max(UHD[0] / width, UHD[1] / height)
    area = min(max_area or Image.MAX_IMAGE_PIXELS, Image.MAX_IMAGE_PIXELS)
    scale = min(1, cover, (area / (width * height)) ** 0.5, MAX_SIDE / max(width, height))
    # Round down to stay within the limits; the margin keeps 3839.9999999 at 3840.
    return int(width * scale + 1e-6), int(height * scale + 1e-6)


def positive_id(value):
    result = int(value)
    if result <= 0:
        raise ValueError("Invalid museum object ID")
    return result


def pixels(width, height):
    """The width and height fields of a candidate: both known, or both None."""
    try:
        width, height = int(width), int(height)
    except (TypeError, ValueError):
        width = height = 0
    known = width > 0 and height > 0
    return {"width": width if known else None, "height": height if known else None}


def resolve(ids, artwork, *, workers=3):
    """Fetch one record per ID. Skip rejected works; raise only when no record could be read."""

    def candidate(object_id):
        try:
            return artwork(object_id), None
        except FetchError as error:
            return None, error
        except OSError:
            return None, FetchError("Museum artwork records could not be reached")
        except ValueError:
            return None, None

    with ThreadPoolExecutor(max_workers=workers) as pool:
        resolved = list(pool.map(candidate, ids))
    items = [item for item, _ in resolved if item]
    if not items:
        error = next((error for _, error in resolved if error), None)
        if error:
            raise error
    return items


def N_(text):
    """Marks an adapter's text for the catalogs. It stays English here: web.py translates it when a page is drawn."""
    return text
