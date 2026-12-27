"""Where a work is filed: its categories, its epoch and the ready-made collections it belongs to.

Everything is read from the record, never from the picture. A work no rule applies to has no category: it can
still be found by museum, epoch and collection, never in a category chosen at random.

Change VERSION with any rule: the works already in the catalogue are then filed again, without the museums.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import date

from ..providers.base import photo_era
from ..providers.commons import DEPICTS
from ..providers.content import flags

VERSION = 2

# In order of priority: a painting's main category is the first that applies. "daily-life" comes last, because
# "man" and "woman" are nearly everywhere.
SHOWN = ("portraits", "still-life", "myths", "sea", "cities", "landscapes", "animals", "daily-life")
CATEGORIES = (*SHOWN, "photographs", "asia")  # the last two say what a work is, not what it shows

EPOCHS = (  # (key, first year, last year)
    ("before-1400", -100_000, 1399), ("1400-1599", 1400, 1599), ("1600-1699", 1600, 1699),
    ("1700-1799", 1700, 1799), ("1800-1869", 1800, 1869), ("1870-1914", 1870, 1914), ("since-1915", 1915, 9999),
)
WIDEST_DATES = 120  # years: a wider range says nothing
COLLECTION_MINIMUM = 40  # works: a smaller collection is not shown


def _words(*patterns):
    return re.compile(r"\b(?:" + "|".join(patterns) + r")\b")


# English words of a title, of the NGA's and the Met's terms, and of Commons' categories, as plain() writes them.
WORDS = {
    "portraits": _words(r"(?:self )?portraits?"),
    "still-life": _words(r"still li(?:fe|fes|ves)", r"flowers?", "floral", r"bouquets?", r"fruits?", "botanical",
                         r"roses", r"tulips?", r"peonies"),
    "myths": _words(r"saints?", "madonna", "virgin", "christ", r"angels?", "biblical", "old testament",
                    "new testament", r"mytholog\w*", "classical", "religious", "religion", "annunciation",
                    "adoration", "holy family", r"allegor\w+", r"gods?", r"goddess(?:es)?", "venus", "apollo",
                    "bacchus", "history paintings"),
    "sea": _words(r"seascapes?", r"marines?", r"seas?", r"oceans?", r"coasts?", "coastal", r"harbou?rs?", r"ships?",
                  r"shipping", r"boats?", r"sailboats?", r"beach(?:es)?", r"seashores?"),
    "cities": _words(r"city", "cities", r"cityscapes?", r"townscapes?", r"streets?", r"buildings?", "architecture",
                     "architectural", r"ruins?", r"church(?:es)?", r"cathedrals?", r"castles?", r"palaces?",
                     r"bridges?", r"temples?", r"towns?", "topographical", "venice"),
    "landscapes": _words(r"landscapes?", r"mountains?", r"rivers?", r"valleys?", r"forests?", r"trees?", r"gardens?",
                         r"waterfalls?", r"lakes?", r"meadows?", r"hills?", r"waterways?", "countryside",
                         "exterior scene"),
    "animals": _words(r"animals?", r"mammals?", r"horses?", r"dogs?", r"cats?", r"birds?", r"cows?", "cattle",
                      "sheep", r"lions?", "deer"),
    "daily-life": _words("daily life", r"m[ae]n", r"wom[ae]n", r"child(?:ren)?", r"girls?", r"boys?", r"musicians?",
                         "genre", r"amusements?", r"occupations?", r"sports?", r"peasants?", r"dancers?", "people"),
}
# The Rijksmuseum's subjects are Iconclass codes. The longest start that matches decides for a code.
ICONCLASS = {
    "25H": "landscapes", "25H13": "sea", "25H23": "sea", "46C2": "sea", "45H": "sea",
    "41E": "still-life", "41A67": "still-life", "25G4": "still-life", "61B": "portraits",
    "25I": "cities", "48A": "cities", "25F": "animals", "34": "animals", "47I2": "animals",
    "41": "daily-life", "42": "daily-life", "43": "daily-life", "47": "daily-life", "33": "daily-life",
    "48C": "daily-life", "11": "myths", "7": "myths", "9": "myths", "44": "myths", "46B": "myths",
}
ICONCLASS_SUBJECT = re.compile(r"Iconclass (\S+?)(?::|$)")
ASIAN_MUSEUMS = _words("palace museum", "shanghai museum", "tokyo national museum", "kyoto national museum",
                       "nara national museum", "national museum of korea", "freer gallery of art", "guimet museum",
                       "musee guimet", "museum of east asian art")

IMPRESSIONISTS = _words(
    "monet", "renoir", "pissarro", "sisley", "morisot", "cassatt", "caillebotte", "degas", "manet", "boudin",
    "cezanne", "van gogh", "gauguin", "seurat", "signac",
)
AMERICANS = _words(
    "thomas cole", r"frederic (?:edwin |e )?church", "bierstadt", "thomas moran", "cropsey",
    r"asher (?:brown |b )?durand", "kensett", r"sanford (?:robinson |r )?gifford", "martin johnson heade",
    "george inness", r"fitz (?:henry|hugh|h) lane", "whittredge", "winslow homer",
)
NOT_BY = _words("after", "follower", "followers", "imitator", "style of", "manner of", "copy", "school of", "circle")
WINTER = _words("winter", r"snow\w*", "ice", "skating", "skaters", "frozen")
VENICE = _words("venice", "grand canal")
# The themes of the seasons, of Christmas and of the night (ready-made playlists): paintings without nudity or violence,
# whatever the household's filter says of paintings.
MOODS = {
    "christmas": _words(r"nativity(?! of (?:the virgin|mary|saint|st)\b)", "birth of christ", "annunciation",
                        r"adoration of the (?:shepherds|magi|kings|child|christ child)", "holy family",
                        "flight into egypt", "christmas"),
    "spring": _words(r"(?<!hot )spring(?:time)?", r"blossom\w*", "in bloom"),
    "summer": _words(r"summer(?:time)?", "haymaking", r"(?<!grape )harvest(?:ers?|ing)?", r"wheat ?fields?"),
    "autumn": _words(r"autumn(?:al)?", "grape harvest", "vintage festival"),
    "night": _words(r"moon(?:light|lit|rise)?", r"night(?:fall)?", "nocturne", "sunset", "dusk", "twilight"),
}
NOT_AT_CHRISTMAS = _words("massacre", "innocents", "herod")
# Asked of Asian works only: Monet's "Japanese Footbridge" is no work of Japan.
JAPAN = _words("japan", "japanese", "fuji", "kyoto", "edo", "tokaido", "hokusai", "hiroshige", "kano", "korin",
               "hoitsu", "okyo", "jakuchu", "buson", "sotatsu", "tosa", "utagawa", "zeshin")


def plain(text):
    text = str(text or "").casefold()
    if not text.isascii():
        text = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))
    return " ".join(re.findall(r"[^\W_]+", text))


def years(text):
    """The first and last year a free text names ("between 1650 and 1660", "17th century"), or (None, None).
    A camera's date is that of a photograph of the work."""
    text = str(text or "")
    found = [int(year) for year in re.findall(r"(?<!\d)\d{3,4}(?!\d)", text)]
    for century in re.findall(r"\b(\d{1,2})(?:st|nd|rd|th)[ -]century", text, re.IGNORECASE):
        found += [int(century) * 100 - 100, int(century) * 100 - 1]
    if not found or re.search(r"exif|\bb\.?\s?c\b", text, re.IGNORECASE) or max(found) > date.today().year:
        return None, None
    return min(found), max(found)


def epoch(begin, end):
    """The epoch of a work made between two years, from the middle of them; None when unknown or too wide."""
    if begin is None or end is None or not 0 <= end - begin <= WIDEST_DATES:
        return None
    middle = (begin + end) // 2
    return next(key for key, first, last in EPOCHS if first <= middle <= last)


def _iconclass(code):
    starts = [start for start in ICONCLASS if code.startswith(start)]
    return ICONCLASS[max(starts, key=len)] if starts else None


def topics(work):
    """The texts that say what a work shows. Other Commons categories name its museum: "Palace Museum" is no city."""
    subjects = work["subjects"]
    if work["source"] == "commons":
        subjects = [text for text in subjects if DEPICTS.search(text)]
    return [plain(text) for text in (work["title"], *subjects)]


def categories(work):
    """The categories of a work, the main one first."""
    found = []
    if work["work_type"] == "photograph":
        found.append("photographs")
    else:
        texts = topics(work)
        codes = {_iconclass(match[1]) for text in work["subjects"] if (match := ICONCLASS_SUBJECT.match(text))}
        found += [key for key in SHOWN if key in codes or any(WORDS[key].search(text) for text in texts)]
    if work["source"] == "met" and work["department"] == "Asian Art" \
            or work["source"] == "commons" and ASIAN_MUSEUMS.search(plain(work["department"])):
        found.append("asia")
    return found


def _by(artists, work):
    artist = plain(work["artist"])
    return bool(artists.search(artist)) and not NOT_BY.search(artist)


def _wide(work):
    return (work["width"] or 0) > (work["height"] or 0)


def collections(work, filed):
    """The ready-made collections a work belongs to, given its categories. Each is a rule: nothing is kept by hand."""
    painting, source = work["work_type"] == "painting", work["source"]
    texts = " | ".join(topics(work))
    tests = {
        "impressionists": painting and _by(IMPRESSIONISTS, work),
        "dutch-golden-age": painting and source == "rijks"
        and epoch(work["begin_year"], work["end_year"]) == "1600-1699",
        "masterpieces": bool(work["highlight"]) and source in ("met", "rijks"),
        "seaside": painting and "sea" in filed and _wide(work),
        "bouquets": "still-life" in filed,
        "winter": painting and bool(WINTER.search(texts)),
        "american-wilderness": painting and _by(AMERICANS, work),
        "venice": painting and bool(VENICE.search(texts)),
        "asian-scrolls": source == "met" and "asia" in filed and _wide(work),
        "early-photography": source in ("nga", "met") and (work["end_year"] or 9999) < 1915
        and photo_era(work["work_type"], work["begin_year"], work["end_year"]) == "old",
        "japan": painting and "asia" in filed
        and bool(JAPAN.search(" | ".join((texts, plain(work["artist"]), plain(work["department"]))))),
    }
    if painting and not flags(work):
        tests |= {key: bool(words.search(texts)) for key, words in MOODS.items()}
        tests["christmas"] = tests["christmas"] and not NOT_AT_CHRISTMAS.search(texts)
    return [key for key, belongs in tests.items() if belongs]


# The pages call these "themes" (« Thèmes »): there, a "collection" is where the household files its own works
# (docs/translating.md, Glossary). The code, the database and the addresses (?by=collection) keep the first name.
COLLECTIONS = ("impressionists", "dutch-golden-age", "masterpieces", "seaside", "bouquets", "winter",
               "american-wilderness", "venice", "asian-scrolls", "early-photography",
               "christmas", "spring", "summer", "autumn", "night", "japan")
