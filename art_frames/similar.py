"""Works close to one the household likes, or to all those it keeps, each with the reason it was chosen.

``labels()`` says what a work is about: from Explorer's catalogue when it has the work, else from its title, its
artist and its year, with the same rules. ``near()`` compares those labels with the catalogue's. A subject, a genre, a
theme or an artist in common makes two works close. The period never does alone: it only ranks works already close.

Everything is computed here, from an index of the catalogue kept in memory. Only a photograph of Unsplash asks for
something else: a search there, when the household saved a key.

A reason is a key, such as "subject:flowers", because what Art Frames stores stays untranslated: ``reason_text()``
puts it in words when a page is drawn.
"""

from __future__ import annotations

import logging
import math
import random
import re
import sqlite3
import threading
from collections import Counter
from dataclasses import dataclass, field, replace

from flask_babel import gettext as _
from flask_babel import lazy_pgettext

from .explorer import labels as names
from .explorer import rules
from .providers import ADAPTERS, STRICT, Criteria, covers_4k
from .providers.content import hurtful
from .query_terms import english

log = logging.getLogger(__name__)

ASIDE_EVERY = 5  # one suggestion in so many is a step aside
CLOSE = 1.5  # how far under the best score a work may still be chosen
FINALISTS = 8  # of each museum, among which chance chooses
SEARCH_PAGES = 3  # of Unsplash, read for one suggestion at most
UNKNOWN_RARITY = 3.0  # of a label the catalogue does not have

# What a work shows, more finely than Explorer's categories: (the category it belongs to, its words as rules.plain()
# writes them, the starts of its Iconclass codes). Christmas has no category: a bauble is not close to all still lifes.
SUBJECTS = {
    "flowers": ("still-life", "flower flowers floral bouquet bouquets rose roses tulip tulips peony peonies sunflower "
                "sunflowers iris irises lily lilies poppy poppies blossom blossoms wildflower wildflowers "
                "flowering petal petals petaled",
                ("25G41", "41A671")),
    "fruit": ("still-life", "fruit fruits apple apples grapes peaches pears lemons oranges plums cherries", ("25G21",)),
    "tables": ("still-life", "breakfast banquet oysters cheese food goblet tableware", ("41C",)),
    "sea": ("sea", "sea seas seascape seascapes ocean oceans coast coasts coastal beach beaches seashore seashores "
            "seaside shore shores wave waves", ("25H13", "25H23")),
    "boats": ("sea", "ship ships shipping boat boats sailboat sailboats vessel vessels harbor harbors harbour harbours "
              "yacht yachts", ("46C2",)),
    "storms": ("sea", "storm storms stormy thunderstorm tempest shipwreck", ()),
    "mountains": ("landscapes", "mountain mountains alps alpine peak peaks cliff cliffs canyon canyons glacier glaciers "
                  "volcano", ("25H11",)),
    "rivers": ("landscapes", "river rivers lake lakes waterfall waterfalls stream streams waterway waterways pond ponds",
               ("25H21",)),
    "forests": ("landscapes", "forest forests wood woods woodland tree trees", ("25H15", "25G3")),
    "gardens": ("landscapes", "garden gardens", ("41A6",)),
    "winter": ("landscapes", "winter snow snowy snowfall ice skating skaters frozen", ()),
    "christmas": (None, "christmas xmas baubles", ()),
    "night": ("landscapes", "moon moonlight moonlit moonrise night nightfall nocturne sunset sunsets dusk twilight", ()),
    "venice": ("cities", "venice", ()),
    "streets": ("cities", "city cities cityscape cityscapes townscape townscapes street streets town towns village "
                "villages skyline", ("25I1",)),
    "churches": ("cities", "church churches cathedral cathedrals abbey chapel temple temples mosque", ("11Q7",)),
    "castles": ("cities", "castle castles palace palaces ruin ruins fort fortress", ()),
    "bridges": ("cities", "bridge bridges", ()),
    "trains": ("cities", "railroad railroads railway railways train trains locomotive locomotives", ()),
    "horses": ("animals", "horse horses", ("46C13",)),
    "cattle": ("animals", "cow cows cattle sheep goat goats herd", ("47I22",)),
    "dogs": ("animals", "dog dogs", ("34B11",)),
    "cats": ("animals", "cat cats", ("34B12",)),
    "birds": ("animals", "bird birds", ("25F3",)),
    "wildlife": ("animals", "lion lions deer bear bears elephant elephants tiger tigers fox foxes wildlife", ("25F2",)),
    "portraits": ("portraits", "portrait portraits", ("61B",)),
    "women": ("daily-life", "woman women lady ladies girl girls", ()),
    "children": ("daily-life", "child children boy boys", ()),
    "farming": ("daily-life", "peasant peasants farmer farmers farm farms haystack haystacks harvest harvesters "
                "shepherd shepherds shepherdess", ("47I1",)),
    "music": ("daily-life", "music musician musicians concert guitar piano violin dance dancer dancers ballet",
              ("48C7", "43C9")),
    "sacred": ("myths", "saint saints madonna virgin christ jesus angel angels biblical testament annunciation nativity "
               "adoration", ("11D", "11F", "11H", "7")),
    "mythology": ("myths", "mythology mythological goddess goddesses venus apollo bacchus", ("9",)),
}
WORDS = {word: key for key, (_genre, words, _codes) in SUBJECTS.items() for word in words.split()}
CODES = {code: key for key, (_genre, _words, codes) in SUBJECTS.items() for code in codes}
# Christmas, in the words of rules.plain(): its tree is no forest.
CHRISTMAS = re.compile(r"\b(?:christmas|xmas|baubles|santa claus|pere noel|(?:sapin|arbre|boule|marche)s? de noel)\b")
NOT_CHRISTMAS = re.compile(r"\bchristmas (?=(?:island|roses?|cactus)\b)")
_TREE, _DECOR = r"(?:pine|fir|spruce|tree)s?", r"(?:decors?|decorations?|ornaments?|garlands?|tinsel)"
DECORATED = re.compile(rf"\b{_TREE}\b.*\b{_DECOR}\b|\b{_DECOR}\b.*\b{_TREE}\b")  # said of a photograph of today only

# What the title of a photograph says of the way it was taken, and the words that say nothing: not to be searched.
SHOOTING = re.compile(
    r"\b(?:(?:black and white|grayscale|greyscale|monochrome) (?=(?:photo|picture|image|shot))|close ?ups?|"
    r"(?:selective|shallow|soft|sharp) focus|focus|(?:low|high|wide) angle|(?:bird|worm)s? (?:s )?eye|"
    r"(?:aerial|top|side|front) view|view|depth of field|long exposure|time ?lapse|tilt shift|macro|bokeh|"
    r"(?:blurred|blurry) background|background|photo(?:s|graph|graphs|graphy|grapher)?|pictures?|images?|shots?)\b")
FILLERS = frozenset(
    "a an the and or of in on at by to with without from for near under over above below behind beside between among "
    "during through into onto against around across along next front top its it is are be being this that these those "
    "there some several many few lot lots one two three four five group bunch pair piece covered surrounded filled "
    "hanging standing sitting lying placed growing taken seen showing s daytime".split())
QUERY_WORDS = 6  # of a title at most: a longer search finds nothing
NEIGHBOURS = {  # of a genre, for a step aside
    "sea": {"landscapes", "cities"}, "cities": {"landscapes", "sea", "daily-life"},
    "landscapes": {"sea", "cities", "animals"}, "animals": {"landscapes", "daily-life"},
    "still-life": {"landscapes", "daily-life"}, "daily-life": {"portraits", "cities", "still-life"},
    "portraits": {"daily-life", "myths"}, "myths": {"portraits", "daily-life"},
}
EPOCHS = [key for key, _first, _last in rules.EPOCHS]
VAGUE_THEMES = {"masterpieces"}  # it says how known a work is, not what it is like

SUBJECT_NAMES = {
    "flowers": lazy_pgettext("subject of works", "Flowers"),
    "fruit": lazy_pgettext("subject of works", "Fruit"),
    "tables": lazy_pgettext("subject of works", "Set tables"),
    "sea": lazy_pgettext("subject of works", "The sea"),
    "boats": lazy_pgettext("subject of works", "Boats"),
    "storms": lazy_pgettext("subject of works", "Storms"),
    "mountains": lazy_pgettext("subject of works", "Mountains"),
    "rivers": lazy_pgettext("subject of works", "Rivers and lakes"),
    "forests": lazy_pgettext("subject of works", "Trees and forests"),
    "gardens": lazy_pgettext("subject of works", "Gardens"),
    "winter": lazy_pgettext("subject of works", "Snow and winter"),
    "christmas": lazy_pgettext("subject of works", "Christmas"),
    "night": lazy_pgettext("subject of works", "Night and twilight"),
    "venice": lazy_pgettext("subject of works", "Venice"),
    "streets": lazy_pgettext("subject of works", "Towns and streets"),
    "churches": lazy_pgettext("subject of works", "Churches and temples"),
    "castles": lazy_pgettext("subject of works", "Castles and ruins"),
    "bridges": lazy_pgettext("subject of works", "Bridges"),
    "trains": lazy_pgettext("subject of works", "Trains"),
    "horses": lazy_pgettext("subject of works", "Horses"),
    "cattle": lazy_pgettext("subject of works", "Cows and sheep"),
    "dogs": lazy_pgettext("subject of works", "Dogs"),
    "cats": lazy_pgettext("subject of works", "Cats"),
    "birds": lazy_pgettext("subject of works", "Birds"),
    "wildlife": lazy_pgettext("subject of works", "Wild animals"),
    "portraits": lazy_pgettext("subject of works", "Portraits"),
    "women": lazy_pgettext("subject of works", "Women"),
    "children": lazy_pgettext("subject of works", "Children"),
    "farming": lazy_pgettext("subject of works", "Life in the fields"),
    "music": lazy_pgettext("subject of works", "Music and dance"),
    "sacred": lazy_pgettext("subject of works", "Sacred scenes"),
    "mythology": lazy_pgettext("subject of works", "Mythology"),
}

# An artist nobody knows, in the words of the museums.
NOBODY = re.compile(r"\b(?:unknown|anonymous|anonym\w*|anoniem|unidentified|unrecorded|inconnue?|onbekend|unbekannt\w*|"
                    r"various|century|not recorded|no artist)\b")
NATIONS = frozenset(
    "american austrian belgian british canadian chinese danish dutch english european flemish french german greek "
    "hungarian indian irish italian japanese korean netherlandish north south norwegian polish portuguese russian "
    "scottish spanish swedish swiss welsh".split())
TRADES = frozenset("artist artists painter painters photographer photographers maker master school".split())


def artist_key(name):
    """One name for an artist, however a museum writes it: "Winslow Homer (American, 1836–1910)" and "Homer, Winslow"
    are the same. None when the artist is unknown, or only the model of the one who made the work ("after Rubens")."""
    name = re.split(r"[;|\n]", str(name or ""))[0]
    # A name, then what the museum says of it: the nationality, the dates.
    parts = [rules.plain(part) for part in re.sub(r"\([^)]*\)?|\[[^\]]*\]?", " ", name).split(",")]
    kept = [part for part in parts if part and not re.search(r"\d{3}", part) and not set(part.split()) <= NATIONS]
    words = re.sub(r"^(?:attributed to|by|photo(?:graph)? by) ", "", " ".join(kept)).split()
    text = " ".join(words)
    if not words or set(words) <= NATIONS | TRADES or NOBODY.search(rules.plain(name)) \
            or rules.NOT_BY.search(text) or re.search(r"\b(?:workshop|studio) of\b", text):
        return None
    return " ".join(sorted(words))


@dataclass(frozen=True)
class Labels:
    """What a work is about. ``kind`` is "painting", "photograph", or None when nothing says it."""

    kind: str | None = None
    artist: str | None = None  # artist_key()
    subjects: frozenset = frozenset()  # of SUBJECTS
    genres: tuple = ()  # Explorer's categories, the main one first, without "photographs"
    epoch: str | None = None  # of rules.EPOCHS
    themes: frozenset = frozenset()  # of rules.COLLECTIONS

    @property
    def genre(self):
        """The main genre; "asia" says where a work is from, not what it shows."""
        return next((key for key in self.genres if key != "asia"), None)

    def tags(self):
        """The labels as texts, such as "subject:flowers": what the library keeps of a rejected work."""
        return [f"artist:{self.artist}"] * bool(self.artist) + [f"epoch:{self.epoch}"] * bool(self.epoch) \
            + [f"{name}:{key}" for name, keys in (("subject", self.subjects), ("genre", self.genres),
                                                  ("theme", self.themes)) for key in sorted(keys)]


def offered(found):
    """The labels a household can keep or take off before a radio, as tags, what says the most first. The genre is
    left out when a subject says it better."""
    genre = found.genre if not found.subjects else None
    return [f"{name}:{key}" for name, keys in (
        ("artist", [found.artist]), ("subject", sorted(found.subjects)), ("theme", sorted(found.themes)),
        ("genre", [genre, "asia" if "asia" in found.genres else None]), ("epoch", [found.epoch])) for key in keys if key]


def only(tags):
    """The Labels these tags say; one that this version does not know is left out."""
    said = {}
    for tag in tags:
        name, _colon, key = tag.partition(":")
        known = {"subject": SUBJECTS, "theme": rules.COLLECTIONS, "genre": rules.CATEGORIES, "epoch": EPOCHS}
        if key and (name == "artist" or key in known.get(name, ())):
            said.setdefault(name, []).append(key)
    return Labels(None, *said.get("artist", [None])[:1], frozenset(said.get("subject", ())), tuple(said.get("genre", ())),
                  *said.get("epoch", [None])[:1], frozenset(said.get("theme", ())))


def tag_text(tag, artist=""):
    """A tag in words, in the language of the page; ``artist`` is the name to give an artist's tag."""
    name, _colon, key = tag.partition(":")
    if name == "artist":
        return re.sub(r"\s*[(\[].*", "", re.split(r"[;|\n]", artist)[0]).strip() or key
    return str(names.EPOCHS[key][0]) if name == "epoch" else reason_text(tag)


def widened(tags, every, genre=None):
    """The Labels a radio looks for, one after the other as each has nothing new left: the ``tags`` kept, ``every``
    tag of its start, then the start's ``genre`` and those of its subjects, and the genres next to them."""
    full = only(every)
    own = list(dict.fromkeys(filter(None, (genre, full.genre, *(SUBJECTS[key][0] for key in sorted(full.subjects))))))
    around = [key for near_to in own for key in sorted(NEIGHBOURS.get(near_to, ()))]
    asia = ("asia",) if "asia" in full.genres else ()
    steps = [only(tags), full, *(Labels(genres=(key, *asia), epoch=full.epoch) for key in dict.fromkeys(own + around))]
    return [step for step in dict.fromkeys(steps) if step.tags()]


def _shown(title, others=(), today=False):
    """The words of these texts that name a subject: {word: the subject}. ``today``: the title is that of a photograph
    of today."""
    text = NOT_CHRISTMAS.sub("", rules.plain(" ".join((title, *others))))
    found = {word: WORDS[word] for word in text.split() if word in WORDS}
    if CHRISTMAS.search(text) or today and DECORATED.search(rules.plain(title)):
        found |= {word: "christmas" for word in ("christmas", *({"tree", "trees"} & found.keys()))}
    return found


def _subjects(work):
    if work["source"] == "commons" and work["work_type"] == "photograph":
        texts = [work["title"], *work["subjects"]]  # its categories do say what it shows
    else:
        texts = rules.topics(work)
    today = work["work_type"] == "photograph" and work["era"] == "modern"
    if today:  # a bird's-eye view shows no bird
        texts = [SHOOTING.sub(" ", rules.plain(text)) for text in texts]
    found = set(_shown(texts[0], texts[1:], today).values())
    for text in work["subjects"]:
        if match := rules.ICONCLASS_SUBJECT.match(text):
            found.update(key for code, key in CODES.items() if match[1].startswith(code))
    return frozenset(found)


def _read(work, filed, themes):
    """The labels of a record, given the categories and the themes Explorer files it in."""
    photograph = work["work_type"] == "photograph"
    subjects = _subjects(work)
    if photograph:  # Explorer files it under "photographs" alone
        # At Christmas, its street or its snow does not make it close to every street or landscape.
        shown = {SUBJECTS[key][0] for key in subjects} if "christmas" not in subjects else ()
        filed = [key for key in rules.SHOWN if key in shown]
    epoch = work["epoch"]
    if photograph and not epoch and work["era"] == "modern":
        epoch = EPOCHS[-1]
    return Labels(work["work_type"], artist_key(work["artist"]), subjects,
                  tuple(key for key in filed if key != "photographs"), epoch, frozenset(themes) - VAGUE_THEMES)


def _kind(art):
    """Whether a work of the library is a painting or a photograph, when its record or its source says it."""
    if art.get("work_type"):
        return "photograph" if art["work_type"] == "photograph" else "painting"
    if re.search(r"\bphoto(?:graph(?:s|y|ie)?)?\b", rules.plain(art["title"])):
        return "photograph"
    offers = set(getattr(ADAPTERS.get(art["source"]), "OFFERS", ()))
    if offers == {"photograph"}:
        return "photograph"
    return "painting" if offers and "photograph" not in offers else None


def labels(art, catalogue=None):
    """The labels of a work of the library, or of a candidate of a search."""
    known = None
    if catalogue is not None:
        try:
            known = catalogue.get(art["source"], art["source_id"])
        except (OSError, sqlite3.Error) as error:
            log.warning("The Explorer catalogue could not be read (%s)", type(error).__name__)
    if known:
        filed = rules.categories(known)
        return _read(known, filed, rules.collections(known, filed))
    begin, end = rules.years(art.get("year"))
    kind = _kind(art)
    era = art.get("era") or ("modern" if art["source"] in ("unsplash", "pexels") else None)
    # A title typed by the household may be in French.
    subjects = [*(art.get("subjects") or []), *english(art["title"])]
    work = {"source": "", "title": art["title"], "artist": art.get("artist") or "", "work_type": kind or "painting",
            "era": era, "subjects": subjects, "department": "", "highlight": False, "width": 2, "height": 1,
            "begin_year": begin, "end_year": end, "epoch": rules.epoch(begin, end)}
    filed = rules.categories(work)
    found = _read(work, filed, rules.collections(work, filed))
    return Labels(kind, found.artist, found.subjects, found.genres, found.epoch, found.themes)


# The index


@dataclass
class _Entry:
    source: str
    source_id: str
    title: str
    artist: str
    year: str
    labels: Labels

    @property
    def key(self):
        return self.source, self.source_id


@dataclass
class _Index:
    """The works of the catalogue that may be suggested, by kind, and how rare each label is among them."""

    entries: dict = field(default_factory=lambda: {"painting": [], "photograph": []})
    rarity: dict = field(default_factory=dict)  # {(kind, tag): the rarer, the higher}
    kinds: dict = field(default_factory=dict)  # {artist: the kind of most of their works}


_kept = {}  # {the catalogue's path: (what the index was made from, the index)}
_lock = threading.Lock()


def _index(catalogue, content, enabled):
    """The index of the catalogue, made again only when the catalogue or the household's filters changed."""
    def stamp():
        found = []
        for path in (catalogue.path, catalogue.path.with_name(catalogue.path.name + "-wal")):
            try:
                info = path.stat()
            except OSError:  # no file yet, or no change under way
                continue
            if info.st_size:
                found.append((path.name, info.st_mtime_ns, info.st_size))
        return found

    with _lock:
        with catalogue.connection():
            pass  # opening then closing it writes what waited to be: the files stay the same after that
        made_from = (content, tuple(enabled), stamp())
        known = _kept.get(catalogue.path)
        if known and known[0] == made_from:
            return known[1]
        index, artists = _Index(), {}
        for work, filed, themes in catalogue.suggestible(content=content, sources=list(enabled)):
            if work["work_type"] not in index.entries:
                continue
            found = _read(work, filed, themes)
            index.entries[found.kind].append(
                _Entry(work["source"], work["source_id"], work["title"], work["artist"], work["year"], found))
            if found.artist:
                artists.setdefault(found.artist, Counter())[found.kind] += 1
        for kind, entries in index.entries.items():
            counts = Counter(tag for entry in entries for tag in entry.labels.tags())
            index.rarity |= {(kind, tag): min(4.0, math.log(len(entries) / count)) for tag, count in counts.items()}
        index.kinds = {artist: counts.most_common(1)[0][0] for artist, counts in artists.items()}
        _kept[catalogue.path] = made_from, index
        return index


# Choosing


def _score(index, start, other):
    """How close two works are. Zero: they share nothing."""
    def rare(name, keys):
        return sum(index.rarity.get((other.kind, f"{name}:{key}"), UNKNOWN_RARITY) for key in keys)

    score = 0.0
    if start.subjects:  # a work that shows everything is close to nothing in particular
        score += rare("subject", start.subjects & other.subjects) / math.sqrt(len(other.subjects) or 1)
    if start.genre and start.genre in other.genres:
        score += 1.0 if start.genre == other.genre else 0.5
    if start.epoch and other.epoch:
        apart = abs(EPOCHS.index(start.epoch) - EPOCHS.index(other.epoch))
        score += (1.5, 0.5)[apart] if apart < 2 else 0
    score += 0.4 * rare("theme", start.themes & other.themes)
    if "asia" in start.genres or "asia" in other.genres:
        score += 1.5 if "asia" in start.genres and "asia" in other.genres else -1.5
    if start.artist and start.artist == other.artist:
        score += 2.5
    return score


DISTANCE = {"artist": 2.0, "subject": 0.6, "genre": 0.4, "theme": 0.3, "epoch": 0.15}


def _distance(rejected, other):
    """How far the works the household rejected push this one away."""
    return sum(DISTANCE[tag.partition(":")[0]] * min(rejected[tag], 3) for tag in other.tags() if tag in rejected) \
        if rejected else 0


def _reason(index, start, other):
    """Why a work is close to another, by what says the most; None when nothing does."""
    if start.artist and start.artist == other.artist:
        return "artist"

    def rarest(name, keys):
        return f"{name}:" + max(sorted(keys), key=lambda key: index.rarity.get((other.kind, f"{name}:{key}"), 0))

    if shared := start.subjects & other.subjects:
        return rarest("subject", shared)
    if shared := start.themes & other.themes:
        return rarest("theme", shared)
    if start.genre and start.genre in other.genres:
        return "genre:" + start.genre
    return None  # the same period alone says nothing


def _aside(start, other):
    """Why a work is a step aside: the same subject at a nearby period, or a nearby genre at the same period with a
    subject or a theme in common. The genre of a photograph is too wide to stand for its subject."""
    if not start.epoch or not other.epoch or start.artist and start.artist == other.artist:
        return None
    shared = start.subjects & other.subjects or start.themes & other.themes
    if abs(EPOCHS.index(start.epoch) - EPOCHS.index(other.epoch)) == 1:
        if shared or start.kind != "photograph" and start.genre and start.genre == other.genre:
            return "aside:epoch:" + other.epoch
    elif shared and start.epoch == other.epoch and other.genre in NEIGHBOURS.get(start.genre, ()) \
            and start.genre not in other.genres:
        return "aside:genre:" + other.genre
    return None


def reason_text(reason):
    """A reason in words, in the language of the page."""
    name, _colon, key = reason.partition(":")
    if name == "artist":
        return _("Same artist")
    if name == "masterpiece":
        return _("A museum masterpiece")
    if name == "epoch":  # of works chosen before it stopped being enough
        return _("Same period")
    if name == "search":
        return _("A similar photograph")
    if name == "subject":
        return str(SUBJECT_NAMES[key])
    if name == "theme":
        return str(names.COLLECTIONS[key])
    if name == "genre":
        return str(names.CATEGORIES[key])
    name, _colon, key = key.partition(":")
    if name == "epoch":
        return _("A step aside: same subject, %(years)s", years=names.EPOCHS[key][0])
    return _("A step aside: same period, %(genre)s", genre=names.CATEGORIES[key])


def _name(title, artist):
    """What tells that two records are the same work: a museum's, and its copy on Commons."""
    artist, title = artist_key(artist), rules.plain(title)
    return (artist, title) if artist and title else None


def _query(title, wanted=None):
    """What to search Unsplash for, from the title of a photograph: what it shows and what describes it (a colour, a
    species, a season), without the way it was taken. ``wanted``: the only subjects still looked for. None when nothing
    is left."""
    if re.match(r"photo by ", title, re.IGNORECASE):
        return None
    text = SHOOTING.sub(" ", rules.plain(title))
    known = _shown(text, today=True)
    words = [word for word in dict.fromkeys(text.split()) if word not in FILLERS and not word.isdecimal()]
    if "christmas" in known and "christmas" not in words:
        words.insert(0, "christmas")
    if wanted is not None and known:
        words = [word for word in words if word not in known or known[word] in wanted]
        if not any(word in known for word in words):
            return None
    first = sorted(words, key=lambda word: word not in known)[:QUERY_WORDS]  # the subjects, then what describes them
    return " ".join(word for word in words if word in first) or None


class _Chooser:
    def __init__(self, library, catalogue, enabled, content, after, searcher, chance, wanted=None):
        self.wanted = wanted  # the Labels to look for in place of the start's own
        self.library, self.catalogue, self.enabled, self.content = library, catalogue, enabled, content
        self.searcher, self.chance = searcher, chance
        self.index = _index(catalogue, content, enabled)
        self.history = list(after)
        self.taken, self.names = library.taken(), set()
        for work in (*library.all(), *self.history):
            self.take(work)
        self.rejected = Counter(tag for tags in library.rejected_labels() for tag in tags)
        self.scores = {}  # {the start's ID: [(score, entry)]}

    def labels(self, art):
        """The labels of a start, its kind settled: that of the artist's other works, else a painting."""
        found = labels(art, self.catalogue)
        kind = found.kind or self.index.kinds.get(found.artist, "painting")
        return replace(self.wanted or found, kind=kind if kind == "photograph" else "painting")

    def _new(self, source, source_id, title, artist):
        name = _name(title, artist)
        return (source, str(source_id)) not in self.taken and (name is None or name not in self.names)

    def take(self, work):
        """Leave this work out from now on, and its copies."""
        self.taken.add((work["source"], str(work["source_id"])))
        self.names.add(_name(work["title"], work["artist"]))

    def _follows(self, artist):
        """Whether a work of this artist may come next: never the same one twice in a row."""
        return not self.history or artist is None or artist != artist_key(self.history[-1]["artist"])

    def step_aside_due(self):
        last = self.history[1 - ASIDE_EVERY:]
        return len(last) == ASIDE_EVERY - 1 and not any(item["aside"] for item in last)

    def _scored(self, art, start):
        if art["id"] not in self.scores:
            found = []
            for entry in self.index.entries[start.kind]:
                if (reason := _reason(self.index, start, entry.labels)) or _aside(start, entry.labels):
                    score = _score(self.index, start, entry.labels) - _distance(self.rejected, entry.labels)
                    found.append((score, entry, reason))
            found.sort(key=lambda item: -item[0])
            self.scores[art["id"]] = found
        return self.scores[art["id"]]

    def from_catalogue(self, art, start, aside):
        """One work of the catalogue. The museums that have a close one are equally likely, whatever their size:
        Commons has more works than all the others."""
        reasons, best, close = None, None, {}
        if aside:  # a nearby period or a nearby genre, in turn by chance
            reasons = self.chance.sample(["aside:epoch:", "aside:genre:"], 2)
        for wanted in reasons or [None]:
            for score, entry, reason in self._scored(art, start):
                if best is not None and score < best - CLOSE:
                    break
                if wanted:
                    reason = _aside(start, entry.labels)
                    if not reason or not reason.startswith(wanted):
                        continue
                if not reason or len(close.get(entry.source, ())) >= FINALISTS \
                        or not self._follows(entry.labels.artist) \
                        or not self._new(*entry.key, entry.title, entry.artist):
                    continue
                best = score if best is None else best
                close.setdefault(entry.source, []).append((score, entry, reason))
            if close:
                break
        if not close:
            return None
        finalists = close[self.chance.choice(sorted(close))]
        _score_, entry, reason = self.chance.choices(finalists, [math.exp(item[0] - best) for item in finalists])[0]
        return self._suggestion(entry.__dict__, art, reason, aside)

    def from_unsplash(self, art, start):
        """One photograph of an Unsplash search for what this one shows; None without a key or an answer."""
        if art["source"] != "unsplash" or "unsplash" not in self.enabled or self.searcher is None:
            return None
        query = _query(art["title"], start.subjects if self.wanted else None)
        if not query:
            return None
        criteria = Criteria(query[:120], work_type="photograph", orientation="landscape", uhd=True,
                            content=self.content)
        cursor = None
        for _page in range(SEARCH_PAGES):
            results = self.searcher.search(criteria, ["unsplash"], cursor)
            new = []
            for item in results.items:
                if item["source"] != "unsplash" or not covers_4k(item["width"], item["height"]) \
                        or item["width"] <= item["height"] or hurtful(item) \
                        or not self._new(item["source"], item["source_id"], item["title"], item["artist"]):
                    continue
                found = labels(item)
                if self._follows(found.artist):
                    new.append((_distance(self.rejected, found), len(new), item, found))
            if new:
                _far, _rank, item, found = min(new, key=lambda entry: entry[:2])
                return self._suggestion(item, art, _reason(self.index, start, found) or "search", False)
            cursor = results.cursor
            if cursor is None:
                return None
        return None

    @staticmethod
    def _suggestion(work, art, reason, aside):
        return {**{key: work[key] for key in ("source", "source_id", "title", "artist", "year")},
                "reason": reason, "aside": aside, "start": art["id"]}

    def next(self, starts):
        """The next suggestion, from the start used the least, never the last one again when there is another."""
        used = Counter(item["start"] for item in self.history)
        last = self.history[-1]["start"] if self.history and len(starts) > 1 else None
        order = sorted((art for art in starts if art[0]["id"] != last),
                       key=lambda art: (used[art[0]["id"]], self.chance.random()))
        for aside in (True, False) if self.step_aside_due() else (False,):
            for art, start in order:
                found = None if aside else self.from_unsplash(art, start)
                if found := found or self.from_catalogue(art, start, aside):
                    self.history.append(found)
                    self.take(found)
                    return found
        return None


def near(library, catalogue, enabled, *, start=None, wanted=None, content=STRICT, count=1, after=(), searcher=None,
         chance=None):
    """New works close to ``start``, a work of the library, or without it to all the works the household keeps.

    Each is {"source", "source_id", "title", "artist", "year", "reason", "aside", "start"}: ``reason`` is for
    reason_text(), ``aside`` says it is a step aside, ``start`` is the ID of the work it comes from. There are fewer
    than ``count`` when the catalogue has no more, and none for a work that says nothing of itself.

    Only landscape 4K works that the household's ``content`` filter lets through, of the museums ``enabled``, that it
    has not and never removed, and none that content.hurtful() leaves out. ``after`` is the suggestions made before, the last one at the end: these keep
    their variety from one call to the next (the last ASIDE_EVERY - 1 are enough for that).

    ``wanted``, some Labels, is what to look for in place of all that ``start`` is about: only its kind still counts.

    ``searcher`` (search.Searcher) continues a photograph of Unsplash there. Without it, or without a key or an
    answer, the catalogue does.
    """
    chooser = _Chooser(library, catalogue, enabled, content, after, searcher, chance or random.SystemRandom(),
                       wanted)
    if start:  # it may be a work the library does not have
        chooser.take(start)
    kept = [start] if start else [art for art in library.all() if art["kind"] == "selection"]
    starts = [(art, found) for art in kept if (found := chooser.labels(art)).tags()]
    suggestions = []
    while starts and len(suggestions) < count and (found := chooser.next(starts)):
        suggestions.append(found)
    return suggestions
