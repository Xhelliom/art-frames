"""National Gallery of Art. It has no search API: we search a local index of its open dataset.

The index holds only works we are sure of: open access, a whole view of the work (no detail, part or back)
and an image that arrives in 4K. In doubt, a work is left out, so neither a search nor an import can reach it.

``refresh()`` downloads three CSV files (about 195 MB) and builds a small SQLite index beside the other data.
The new index replaces the old one only once it is complete. ``Refresher`` does this each week on its own thread.

A browser may meet an anti-bot check on the museum's image server, so the pages never ask it: ``thumbnail()`` does,
and keeps what it gets. A refusal is never worked around: the pages then show that there is no preview.
"""

from __future__ import annotations

import csv
import http.client
import io
import logging
import os
import re
import sqlite3
import threading
import time
import unicodedata
from contextlib import closing
from pathlib import Path

from PIL import Image

from ..config import private_write
from ..network import FetchError, download, fetch
from .base import LIMIT, Criteria, covers_4k, photo_era, pixels, positive_id

NAME = "National Gallery of Art"
COLLECTION_URL = "https://www.nga.gov/collection"
DATASET = "https://raw.githubusercontent.com/NationalGalleryOfArt/opendata/main/data/"
IIIF = "https://api.nga.gov/iiif/"
HOSTS = {"api.nga.gov", "raw.githubusercontent.com"}
FILTERS = frozenset({"artist", "period", "work_type", "orientation", "uhd"})
OFFERS = ("painting", "photograph")
OFFERS_4K = True
UNAVAILABLE = None
PROXY_THUMBS = True  # the pages show thumbnail(), not the "thumb" address
PLACEHOLDER = True  # without a thumbnail a work is still offered, with a "no preview" picture
THUMB_BYTES = 2_000_000
THUMBS_KEPT = 2000  # on disk, about 200 MB; the oldest leave
WORK_TYPES = {"painting": "Painting", "photograph": "Photograph"}  # the dataset's classifications
WIDTH, MAX_HEIGHT = 3840, 4096  # the width we ask for; the image server never sends a taller image
MAX_FILE = 400_000_000
RESUMES = 20  # how often a file cut short is continued
DAY, WEEK = 86_400, 7 * 86_400
TICK = 60
# Title words of an image that does not show the whole front of a work.
NOT_WHOLE = re.compile(r"\b(details?|verso|reverse|partial|fragments?)\b|[\[(][^\])]*\bback\b[^\])]*[\])]")
TERM_TYPES = {"Keyword", "Theme"}  # the dataset's terms about what a work shows
SAME_SHAPE = 0.02  # how far apart the proportions of two images of one view may be
IMAGE_URL = re.compile(re.escape(IIIF) + r"([0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12})")

log = logging.getLogger(__name__)
_folder: Path | None = None


class IndexNotReady(FetchError):
    def __init__(self):
        super().__init__("The National Gallery of Art index is not ready yet")


def use(root: Path):
    """Keep the index in this data folder."""
    global _folder
    _folder = Path(root) / "nga"


def _index() -> Path:
    if _folder is None:
        raise IndexNotReady()
    return _folder / "index.sqlite3"


def updated_at() -> float:
    """When the index was last built, or 0 without an index that can be searched by subject."""
    try:
        index = _index()
        built = index.stat().st_mtime
        with closing(sqlite3.connect(index.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            columns = {row[1] for row in db.execute("PRAGMA table_info(work)")}
    except (OSError, IndexNotReady, sqlite3.Error):
        return 0
    return built if {"subjects", "subject_text", "school"} <= columns else 0  # an older index is rebuilt at once


def _plain(text):
    """Lower case without accents."""
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c)).casefold()


def _fold(text):
    """Words in lower case without accents, between spaces: " edouard manet " for "Édouard Manet"."""
    words = re.findall(r"[^\W_]+", _plain(text))
    return " " + " ".join(words) + " "


def _good_4k(width, height):
    """Whether the original, and the 3840 px wide image the server sends for it, both cover the screen."""
    scale = min(WIDTH / width, MAX_HEIGHT / height)
    return covers_4k(width, height) and covers_4k(round(width * scale), round(height * scale))


# Building the index


def _rows(path, *columns):
    with open(path, encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if not set(columns) <= set(reader.fieldnames or ()):
            raise ValueError(f"The National Gallery of Art file {path.stem} has unexpected columns")
        yield from reader


def _number(text):
    try:
        return int(text)
    except (TypeError, ValueError):
        return None


def _images(path):
    """The open-access image of each work: {object ID: (uuid, width, height)}."""
    views = {}
    columns = ("iiifurl", "viewtype", "width", "height", "openaccess", "depictstmsobjectid", "maxpixels")
    for row in _rows(path, *columns):
        # A pixel limit would make the size of the imported image uncertain.
        if row["openaccess"] != "1" or row["viewtype"] != "primary" or row["maxpixels"]:
            continue
        address = IMAGE_URL.fullmatch(row["iiifurl"] or "")
        width, height = pixels(row["width"], row["height"]).values()
        if address and width:
            views.setdefault(row["depictstmsobjectid"], []).append((address[1], width, height))
    images = {}
    for key, found in views.items():
        # Several primary images are scans of one view only if their proportions agree. Keep the largest.
        shapes = [width / height for _, width, height in found]
        if max(shapes) / min(shapes) - 1 <= SAME_SHAPE:
            best = max(found, key=lambda image: (image[1] * image[2], image[0]))
            if _good_4k(*best[1:]):
                images[key] = best
    return images


def _terms(path):
    """What each work shows, {object ID: terms}, and the school each belongs to, {object ID: school}."""
    terms, schools = {}, {}
    for row in _rows(path, "objectid", "termtype", "term"):
        term = " ".join((row["term"] or "").split())
        # Each type also has a root entry named after itself.
        if row["termtype"] in TERM_TYPES and term and term != row["termtype"] + "s":
            terms.setdefault(row["objectid"], {})[term] = None
        elif row["termtype"] == "School" and term and term != "Schools":
            schools.setdefault(row["objectid"], term)
    return terms, schools


def _works(path, images, terms, schools):
    columns = ("objectid", "title", "displaydate", "beginyear", "endyear", "attribution", "classification",
               "subclassification")
    for row in _rows(path, *columns):
        image = images.get(row["objectid"])
        object_id = _number(row["objectid"])
        if not image or not object_id or object_id < 0:
            continue
        title = (row["title"] or "").strip()[:300] or "Untitled"
        if NOT_WHOLE.search(_plain(row["title"] or "")) or "fragment" in _plain(row["subclassification"] or ""):
            continue
        artist = (row["attribution"] or "").strip()[:300]
        yield (
            object_id, title, artist, row["displaydate"] or "",
            _number(row["beginyear"]), _number(row["endyear"]), row["classification"] or "",
            *image, _fold(artist), _fold(f"{title} {artist}"), "\n".join(terms.get(row["objectid"], ())),
            _fold(" ".join(terms.get(row["objectid"], ()))), schools.get(row["objectid"], ""),
        )


def _build(target, objects, published, subjects):
    images, (terms, schools) = _images(published), _terms(subjects)
    with closing(sqlite3.connect(target)) as db:
        db.execute(
            """CREATE TABLE work (
                id INTEGER PRIMARY KEY, title TEXT, artist TEXT, year TEXT, begin_year INTEGER, end_year INTEGER,
                classification TEXT, uuid TEXT, width INTEGER, height INTEGER,
                artist_text TEXT, all_text TEXT, subjects TEXT, subject_text TEXT, school TEXT
            )"""
        )
        db.executemany(f"INSERT OR IGNORE INTO work VALUES ({','.join('?' * 15)})",
                       _works(objects, images, terms, schools))
        if not db.execute("SELECT COUNT(*) FROM work").fetchone()[0]:
            raise ValueError("The National Gallery of Art files hold no usable work")
        db.commit()


def refresh(*, download=download):
    """Build a new index from today's dataset. On any failure the previous index stays as it is."""
    index = _index()
    index.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    files = ("objects.csv", "published_images.csv", "objects_terms.csv")
    parts = {name: index.parent / f"{name}.part" for name in (*files, "index")}
    try:
        for part in parts.values():
            part.unlink(missing_ok=True)  # left by a run that was stopped
        for name in files:
            download(DATASET + name, parts[name], hosts=HOSTS, limit=MAX_FILE, resumes=RESUMES)
        _build(parts["index"], *(parts[name] for name in files))
        os.replace(parts["index"], index)
    finally:
        for part in parts.values():
            part.unlink(missing_ok=True)


class Refresher:
    """Refreshes the index each week while the museum is enabled. A failed refresh is tried again a day later."""

    def __init__(self, enabled, *, refresh=refresh, clock=time.time, delay=TICK):
        self.enabled, self.refresh, self.clock, self.delay = enabled, refresh, clock, delay
        self.failed_at = 0.0
        self.stopping = threading.Event()
        self.thread = None

    def run_if_due(self):
        now = self.clock()
        if not self.enabled() or now - updated_at() < WEEK or now - self.failed_at < DAY:
            return False
        try:
            self.refresh()
            log.info("The National Gallery of Art index is up to date")
        except Exception as error:
            self.failed_at = now
            log.warning("The National Gallery of Art index could not be refreshed (%s)", type(error).__name__)
        return True

    def _loop(self):
        wait = self.delay
        while not self.stopping.wait(wait):
            wait = TICK
            try:
                self.run_if_due()
            except Exception as error:
                log.warning("The National Gallery of Art index was not checked (%s)", type(error).__name__)

    def start(self):
        self.thread = threading.Thread(target=self._loop, name="art-frames-nga", daemon=True)
        self.thread.start()

    def stop(self):
        self.stopping.set()


# Searching it


def _select(where, values):
    index = _index()
    if not index.is_file():
        raise IndexNotReady()
    with closing(sqlite3.connect(index.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        return db.execute(f"SELECT * FROM work WHERE {where}", values).fetchall()


def _has_subject_text():
    index = _index()
    if not index.is_file():
        raise IndexNotReady()
    with closing(sqlite3.connect(index.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        return "subject_text" in {row[1] for row in db.execute("PRAGMA table_info(work)")}


def _candidate(row):
    base = f"{IIIF}{row['uuid']}/full/"
    work_type = next((k for k, v in WORK_TYPES.items() if v == row["classification"]), None)
    return {
        "source": "nga",
        "source_id": str(row["id"]),
        "title": row["title"],
        "artist": row["artist"],
        "year": row["year"],
        "work_type": work_type,
        "era": photo_era(work_type, row["begin_year"], row["end_year"]),
        "image": f"{base}{WIDTH},/0/default.jpg",
        "thumb": base + "!640,640/0/default.jpg",
        "source_url": f"https://www.nga.gov/collection/art-object-page.{row['id']}.html",
        # An index built before subjects has none until its refresh.
        "subjects": (dict(row).get("subjects") or "").splitlines(),
        "license": "CC0",
        "rights": "Public domain · National Gallery of Art (CC0)",
        **pixels(row["width"], row["height"]),
    }


def browse(after, limit):
    """Every painting and photograph of the index in turn, for the local catalogue: its ID, its candidate, and
    what only the catalogue keeps."""
    marks = ",".join("?" * len(WORK_TYPES))
    rows = _select(f"id > ? AND classification IN ({marks}) ORDER BY id LIMIT ?", (after, *WORK_TYPES.values(), limit))
    return [(row["id"], {
        **_candidate(row), "begin_year": row["begin_year"], "end_year": row["end_year"],
        "classification": row["classification"], "department": dict(row).get("school") or "",
    }) for row in rows]


def artwork(object_id):
    rows = _select("id = ?", (positive_id(object_id),))
    if not rows:
        raise ValueError("This artwork has no public-domain image available")
    return _candidate(rows[0])


def thumbnail(object_id) -> bytes:
    """The JPEG thumbnail of a work, from disk or else from the museum. Raises when there is none to show."""
    address = artwork(object_id)["thumb"]
    # Named after the image, not the work: a new index may give a work another picture.
    path = _folder / "thumbs" / f"{IMAGE_URL.match(address)[1]}.jpg"
    try:
        return path.read_bytes()
    except FileNotFoundError:
        pass
    try:
        data = fetch(address, hosts={"api.nga.gov"}, limit=THUMB_BYTES)
        with Image.open(io.BytesIO(data), formats=["JPEG"]) as picture:
            picture.load()  # refuses a page sent instead of the picture, and a picture cut short
    except (http.client.HTTPException, SyntaxError, Image.DecompressionBombError) as error:
        raise FetchError("The museum sent no picture") from error
    _keep(path, data)
    return data


def _keep(path, data):
    """Write a thumbnail and drop the oldest over THUMBS_KEPT. A full disk only means it is asked again."""
    try:
        private_write(path, data)
        kept = sorted(path.parent.glob("*.jpg"), key=lambda file: file.stat().st_mtime)
        for old in kept[:-THUMBS_KEPT]:
            old.unlink(missing_ok=True)
    except OSError as error:  # also a file another request has just dropped
        log.warning("A National Gallery of Art thumbnail was not kept (%s)", type(error).__name__)


def search(criteria: Criteria, cursor: int | None = None):
    words = _fold(criteria.query).split()  # each must be a whole word of the work
    if not words:
        return [], None
    page = cursor or 1
    # Each word is a word of the title, the artist or the subjects. An index not yet rebuilt has no subject text.
    column = "artist_text" if criteria.artist else "all_text || subject_text" if _has_subject_text() else "all_text"
    where, values = [f"instr({column}, ?) > 0"] * len(words), [f" {word} " for word in words]
    # A work made over several years matches a period that it overlaps.
    begin, end = criteria.period()
    for clause, value in (
        ("end_year >= ?", begin),
        ("begin_year <= ?", end),
        ("classification = ?", WORK_TYPES.get(criteria.work_type)),
    ):
        if value is not None:
            where.append(clause)
            values.append(value)
    if criteria.orientation:
        where.append("width > height" if criteria.orientation == "landscape" else "height > width")
    rows = _select(" AND ".join(where) + " ORDER BY id LIMIT ? OFFSET ?", (*values, LIMIT + 1, (page - 1) * LIMIT))
    return [_candidate(row) for row in rows[:LIMIT]], page + 1 if len(rows) > LIMIT else None
