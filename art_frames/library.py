"""SQLite catalog, daily selections, and normalized images owned by Art Frames."""

from __future__ import annotations

import hashlib
import io
import json
import re
import secrets
import sqlite3
import threading
import unicodedata
import uuid
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from flask_babel import gettext as _
from PIL import Image, ImageColor, ImageDraw, ImageOps

from .config import private_write
from .playlists import DISCOVERY, RADIO  # also the search_id of the works they bring

Image.MAX_IMAGE_PIXELS = 40_000_000
SIZE = (3840, 2160)
IMPORT_MIN_SIDE = 3840  # a bulk import skips a smaller image unless told otherwise
MAX_SIDE = 7680  # a stored original is reduced to this on its long side
TILE_SIZE = (480, 270)  # the small picture of the JSON API (api_web.py)
PICTURE_SIZE = (1040, 780)  # at most, for the whole picture of the JSON API
VARIANTS = ("original", "display", "thumb", "plain", "tile", "picture")  # every image file of one artwork
KEEP_DISCOVERY = timedelta(days=30)  # a discovery not kept is removed this long after it was shown
SHOWN_FORMAT = "%Y-%m-%d %H:%M:%S"  # UTC, as SQLite writes CURRENT_TIMESTAMP
SEARCH_NAME_MAX = 80
COLLECTION_NAME_MAX = 80
DEFAULT_FITS = ("whole", "fill", "fill_little")  # the household's default framing: see Library.framing
LITTLE_CUT = 0.15  # "fill_little" fills the screen when it cuts at most this share of the picture


def _art_geometry(size, fit, zoom, border):
    inner = (SIZE[0] - 2 * border, SIZE[1] - 2 * border)
    scale = (max if fit == "crop" else min)(inner[0] / size[0], inner[1] / size[1]) * zoom
    fitted = (max(1, min(inner[0], round(size[0] * scale))), max(1, min(inner[1], round(size[1] * scale))))
    return scale, fitted


def _cut(size, border):
    """The share of the picture that filling the screen cuts away (0 when it is the screen's own shape)."""
    inner = (SIZE[0] - 2 * border, SIZE[1] - 2 * border)
    ratio = (size[0] / size[1]) / (inner[0] / inner[1])
    return 1 - min(ratio, 1 / ratio)


def _mat_edge(display, bounds, border, color):
    """A shallow cut edge lit from above-left, sized in output pixels."""
    left, top, right, bottom = bounds
    depth = min(6, border)
    rgb = ImageColor.getrgb(color)
    shade = tuple(round(channel * .88) for channel in rgb)
    light = tuple(round(channel + (255 - channel) * .38) for channel in rgb)
    draw = ImageDraw.Draw(display)
    draw.polygon([(left-depth, top-depth), (right+depth-1, top-depth), (right-1, top), (left, top)], fill=shade)
    draw.polygon([(left-depth, top-depth), (left, top), (left, bottom-1), (left-depth, bottom+depth-1)], fill=shade)
    draw.polygon([(left-depth, bottom+depth-1), (left, bottom-1), (right-1, bottom-1), (right+depth-1, bottom+depth-1)], fill=light)
    draw.polygon([(right+depth-1, top-depth), (right-1, top), (right-1, bottom-1), (right+depth-1, bottom+depth-1)], fill=light)
    # Feather a small contact shadow into the painting, rather than a heavy frame.
    draw = ImageDraw.Draw(display, "RGBA")
    shadow = min(10, border, (right-left)//2, (bottom-top)//2)
    for offset in range(shadow):
        alpha = round(35 * (1-offset/shadow)**2)
        draw.line((left+offset, top+offset, right-1, top+offset), fill=(0, 0, 0, alpha))
        draw.line((left+offset, top+offset+1, left+offset, bottom-1), fill=(0, 0, 0, round(alpha*.65)))


class TooManyPixels(ValueError):
    """The picture is larger than Image.MAX_IMAGE_PIXELS."""


class Library:
    def __init__(self, root: Path):
        self.root = root
        self.presentation_lock = threading.RLock()
        self.images = root / "artwork"
        self.images.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.path = root / "catalog.sqlite3"
        with self.connection() as db:
            db.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS schema_version(version INTEGER NOT NULL);
                INSERT INTO schema_version SELECT 1 WHERE NOT EXISTS(SELECT 1 FROM schema_version);
                CREATE TABLE IF NOT EXISTS artwork (
                    id TEXT PRIMARY KEY, title TEXT NOT NULL, artist TEXT NOT NULL DEFAULT '',
                    year TEXT NOT NULL DEFAULT '', source TEXT NOT NULL, source_id TEXT NOT NULL,
                    source_url TEXT NOT NULL DEFAULT '', rights TEXT NOT NULL DEFAULT '',
                    selected INTEGER NOT NULL DEFAULT 1, fit TEXT NOT NULL DEFAULT 'contain',
                    focal_x REAL NOT NULL DEFAULT 0.5, focal_y REAL NOT NULL DEFAULT 0.5,
                    zoom REAL NOT NULL DEFAULT 1.0,
                    mat_width REAL NOT NULL DEFAULT 0.0,
                    mat_color TEXT NOT NULL DEFAULT '#e9e2d7',
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    kind TEXT NOT NULL DEFAULT 'selection' CHECK(kind IN ('selection', 'discovery')),
                    search_id TEXT, shown_at TEXT,
                    UNIQUE(source, source_id)
                );
                CREATE TABLE IF NOT EXISTS art_days (
                    day TEXT PRIMARY KEY, artwork_id TEXT NOT NULL REFERENCES artwork(id)
                );
                CREATE TABLE IF NOT EXISTS display_art_days (
                    display_id TEXT NOT NULL, day TEXT NOT NULL,
                    artwork_id TEXT NOT NULL REFERENCES artwork(id),
                    PRIMARY KEY(display_id, day)
                );
                CREATE TABLE IF NOT EXISTS art_turns(
                    display_id TEXT NOT NULL, day TEXT NOT NULL, source TEXT NOT NULL,
                    artwork_id TEXT, done INTEGER NOT NULL DEFAULT 0, tried_at TEXT,
                    PRIMARY KEY(display_id, day)
                );
                CREATE TABLE IF NOT EXISTS blacklist(
                    source TEXT NOT NULL, source_id TEXT NOT NULL, PRIMARY KEY(source, source_id)
                );
                CREATE TABLE IF NOT EXISTS seen(
                    source TEXT NOT NULL, source_id TEXT NOT NULL, PRIMARY KEY(source, source_id)
                );
                CREATE TABLE IF NOT EXISTS searches(
                    id TEXT PRIMARY KEY, name TEXT NOT NULL, providers TEXT NOT NULL, criteria TEXT NOT NULL,
                    cursor TEXT, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS playlists(
                    id TEXT PRIMARY KEY, name TEXT NOT NULL, starts TEXT, ends TEXT,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS playlist_artworks(
                    playlist_id TEXT NOT NULL REFERENCES playlists(id) ON DELETE CASCADE,
                    artwork_id TEXT NOT NULL REFERENCES artwork(id) ON DELETE CASCADE,
                    ready INTEGER NOT NULL DEFAULT 0,
                    PRIMARY KEY(playlist_id, artwork_id)
                );
                CREATE TABLE IF NOT EXISTS playlist_searches(
                    playlist_id TEXT NOT NULL REFERENCES playlists(id) ON DELETE CASCADE,
                    search_id TEXT NOT NULL REFERENCES searches(id) ON DELETE CASCADE,
                    PRIMARY KEY(playlist_id, search_id)
                );
                CREATE TABLE IF NOT EXISTS collections(
                    id TEXT PRIMARY KEY, name TEXT NOT NULL, key TEXT UNIQUE,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS collection_artworks(
                    collection_id TEXT NOT NULL REFERENCES collections(id) ON DELETE CASCADE,
                    artwork_id TEXT NOT NULL REFERENCES artwork(id) ON DELETE CASCADE,
                    added_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY(collection_id, artwork_id)
                );
                CREATE TABLE IF NOT EXISTS playlist_collections(
                    playlist_id TEXT NOT NULL REFERENCES playlists(id) ON DELETE CASCADE,
                    collection_id TEXT NOT NULL REFERENCES collections(id) ON DELETE CASCADE,
                    PRIMARY KEY(playlist_id, collection_id)
                );
                CREATE TABLE IF NOT EXISTS playlist_explorer(  -- feed: see explorer/catalogue.py, is_feed
                    playlist_id TEXT NOT NULL REFERENCES playlists(id) ON DELETE CASCADE,
                    feed TEXT NOT NULL, PRIMARY KEY(playlist_id, feed)
                );
                CREATE TABLE IF NOT EXISTS state(key TEXT PRIMARY KEY, value TEXT NOT NULL);
            """)
            version = db.execute("SELECT version FROM schema_version").fetchone()[0]
            if version != 1:
                raise RuntimeError("This catalog needs a compatible Art Frames version")
            db.execute("BEGIN IMMEDIATE")
            columns = {row["name"] for row in db.execute("PRAGMA table_info(artwork)")}
            if "credit_url" not in columns:  # the link of a credit that has one (Unsplash's photographer)
                db.execute("ALTER TABLE artwork ADD COLUMN credit_url TEXT NOT NULL DEFAULT ''")
            if "zoom" not in columns:
                db.execute("ALTER TABLE artwork ADD COLUMN zoom REAL NOT NULL DEFAULT 1.0")
            if "fit_manual" not in columns:
                # 1 once someone set this artwork's framing by hand: the household default never changes it.
                # An artwork framed before this setting existed counts as set by hand when it is not the plain default.
                db.execute("ALTER TABLE artwork ADD COLUMN fit_manual INTEGER NOT NULL DEFAULT 0")
                db.execute("UPDATE artwork SET fit_manual=1 WHERE fit!='contain' OR zoom!=1.0 "
                           "OR focal_x!=0.5 OR focal_y!=0.5")
            if "mat_width" not in columns:
                db.execute("ALTER TABLE artwork ADD COLUMN mat_width REAL NOT NULL DEFAULT 0.0")
            if "mat_color" not in columns:
                db.execute("ALTER TABLE artwork ADD COLUMN mat_color TEXT NOT NULL DEFAULT '#e9e2d7'")
            if "kind" not in columns:  # every artwork saved before discoveries is the owner's selection
                db.execute("ALTER TABLE artwork ADD COLUMN kind TEXT NOT NULL DEFAULT 'selection' "
                           "CHECK(kind IN ('selection', 'discovery'))")
            if "search_id" not in columns:
                db.execute("ALTER TABLE artwork ADD COLUMN search_id TEXT")
            if "reason" not in columns:  # why Discovery chose it: similar.reason_text() puts it in words
                db.execute("ALTER TABLE artwork ADD COLUMN reason TEXT NOT NULL DEFAULT ''")
            if "close_to" not in columns:  # the ID of the kept artwork it is close to, which may be gone since
                db.execute("ALTER TABLE artwork ADD COLUMN close_to TEXT NOT NULL DEFAULT ''")
            if "shown_at" not in columns:
                db.execute("ALTER TABLE artwork ADD COLUMN shown_at TEXT")
            if "via" not in {row["name"] for row in db.execute("PRAGMA table_info(art_turns)")}:
                # A playlist's turn: see playlists.WORKS.
                db.execute("ALTER TABLE art_turns ADD COLUMN via TEXT")
            if "labels" not in {row["name"] for row in db.execute("PRAGMA table_info(blacklist)")}:
                # What the rejected work was about (similar.Labels.tags), so that close works come less often.
                db.execute("ALTER TABLE blacklist ADD COLUMN labels TEXT NOT NULL DEFAULT '[]'")
            if "stopped" not in {row["name"] for row in db.execute("PRAGMA table_info(playlists)")}:
                # 1 when someone switched the playlist off: it does not play, even during its dates.
                db.execute("ALTER TABLE playlists ADD COLUMN stopped INTEGER NOT NULL DEFAULT 0")
            if "ready" not in {row["name"] for row in db.execute("PRAGMA table_info(playlist_artworks)")}:
                # 1 for a discovery that plays in the playlist without having been shown first.
                db.execute("ALTER TABLE playlist_artworks ADD COLUMN ready INTEGER NOT NULL DEFAULT 0")
        self.path.chmod(0o600)

    @contextmanager
    def connection(self):
        with sqlite3.connect(self.path, timeout=15) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            yield db

    def all(self):
        with self.connection() as db:
            return [dict(row) for row in db.execute("SELECT * FROM artwork ORDER BY created_at DESC, id")]

    def get(self, art_id):
        with self.connection() as db:
            row = db.execute("SELECT * FROM artwork WHERE id=?", (art_id,)).fetchone()
            if row is None:
                raise ValueError(_("Artwork was not found"))
            return dict(row)

    def find(self, source, source_id):
        """The ID of the artwork that came from there, or None."""
        with self.connection() as db:
            row = db.execute("SELECT id FROM artwork WHERE source=? AND source_id=?", (source, source_id)).fetchone()
            return row[0] if row else None

    def path_for(self, art_id: str, variant="display") -> Path:
        # Never interpolate arbitrary browser paths into filesystem operations.
        normalized = str(uuid.UUID(art_id))
        if normalized != art_id or variant not in VARIANTS:
            raise ValueError("Invalid artwork path")
        return self.images / f"{art_id}-{variant}.jpg"

    def add(
        self,
        data: bytes,
        *,
        title: str,
        artist="",
        year="",
        source="upload",
        source_id: str | None = None,
        source_url="",
        rights="User supplied",
        kind="selection",
        search_id: str | None = None,
        credit_url="",
        reason="",
        close_to="",
    ) -> str:
        """Add an artwork. ``reason`` and ``close_to`` say why Discovery chose it: a key for
        similar.reason_text(), and the ID of the kept artwork it is close to."""
        if not title.strip() or len(title) > 300 or len(artist) > 300:
            raise ValueError(_("Give the artwork a title up to 300 characters"))
        source_id = source_id or str(uuid.uuid4())
        with self.connection() as db:
            existing = db.execute(
                "SELECT id FROM artwork WHERE source=? AND source_id=?", (source, source_id)
            ).fetchone()
            if existing:
                if kind == "selection":  # chosen by hand: a discovery of the same work is now kept
                    db.execute("UPDATE artwork SET kind='selection' WHERE id=? AND kind!='selection'", (existing[0],))
                return existing[0]
        with Image.open(io.BytesIO(data)) as raw:
            if raw.format not in {"JPEG", "PNG", "WEBP"}:
                raise ValueError(_("Upload a JPEG, PNG, or WebP image"))
            if raw.width * raw.height > Image.MAX_IMAGE_PIXELS:
                raise TooManyPixels(_("Image exceeds the 40 megapixel limit"))
            image = ImageOps.exif_transpose(raw).convert("RGB")
            image.thumbnail((MAX_SIDE, MAX_SIDE), Image.Resampling.LANCZOS)
        art_id = str(uuid.uuid4())
        output = io.BytesIO()
        image.save(output, "JPEG", quality=95)  # drops EXIF and other embedded metadata
        private_write(self.path_for(art_id, "original"), output.getvalue())
        self._render(art_id, image, *self._default_framing(image.size, 0))
        try:
            with self.connection() as db:
                db.execute(
                    """INSERT INTO artwork(id,title,artist,year,source,source_id,source_url,rights,kind,search_id,credit_url,reason,close_to)
                              VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (art_id, title.strip(), artist, year, source, source_id, source_url, rights, kind, search_id,
                     credit_url, reason, close_to),
                )
        except Exception:
            for variant in ("original", "display", "thumb", "plain"):
                self.path_for(art_id, variant).unlink(missing_ok=True)
            raise
        return art_id

    def import_image(self, data: bytes, filename: str, *, force=False, collection_id="") -> str:
        """Add one file of a bulk import. Says "imported", "duplicate", "small" or "failed". The image is filed in
        the collection, if one is given, even when it was already here."""
        digest = hashlib.sha256(data).hexdigest()
        with self.connection() as db:
            known = db.execute("SELECT id FROM artwork WHERE source='import' AND source_id=?", (digest,)).fetchone()
        if known:
            if collection_id:
                self.add_to_collection(collection_id, [known["id"]])
            return "duplicate"
        try:
            with Image.open(io.BytesIO(data)) as raw:
                if raw.format not in {"JPEG", "PNG", "WEBP"}:
                    return "failed"
                long_side = max(raw.size)
        except (OSError, ValueError, Image.DecompressionBombError):
            return "failed"
        if long_side < IMPORT_MIN_SIDE and not force:
            return "small"
        stem = re.sub(r"\s+", " ", re.sub(r"[_-]+", " ", Path(filename.replace("\\", "/")).stem)).strip()
        try:
            art_id = self.add(data, title=stem[:300] or "Untitled", source="import", source_id=digest,
                              rights="Personal import")
        except (OSError, ValueError, Image.DecompressionBombError):
            return "failed"
        if collection_id:
            self.add_to_collection(collection_id, [art_id])
        return "imported"

    def default_fit(self):
        """The household's default framing: "whole" (the whole artwork), "fill" or "fill_little"."""
        value = self.state("default_fit", "whole")
        return value if value in DEFAULT_FITS else "whole"

    def set_default_fit(self, value):
        if value not in DEFAULT_FITS:
            raise ValueError(_("Invalid fitting options"))
        self.set_state("default_fit", value)

    def _default_framing(self, size, border):
        """(fit, x, y, zoom) the household default gives a picture of this size. It crops, never stretches."""
        default = self.default_fit()
        if default == "fill" or default == "fill_little" and _cut(size, border) <= LITTLE_CUT:
            return "crop", 0.5, 0.5, 1.0
        return "contain", 0.5, 0.5, 1.0

    def framing(self, art):
        """(fit, x, y, zoom) this artwork is shown with: its own when set by hand, else the household default's.

        The default cuts around the artwork's focal point.
        """
        if art["fit_manual"]:
            return art["fit"], art["focal_x"], art["focal_y"], art["zoom"]
        with Image.open(self.path_for(art["id"], "original")) as original:
            size = original.size
        fit, _x, _y, zoom = self._default_framing(size, round(SIZE[1] * art["mat_width"]))
        return fit, art["focal_x"], art["focal_y"], zoom

    def ensure_framing(self, art_id):
        """Draw the stored pictures again when the household default changed what this artwork shows.

        This is how a changed default reaches the artworks one at a time, when someone looks at each.
        Without the original it does nothing.
        """
        with self.presentation_lock:
            art = self.get(art_id)
            try:
                wanted = list(self.framing(art))
            except OSError:
                return art
            # Before this was recorded, the pictures showed what the row says.
            drawn = self.state("rendered:" + art_id, [art["fit"], art["focal_x"], art["focal_y"], art["zoom"]])
            if drawn != wanted:
                with Image.open(self.path_for(art_id, "original")) as original:
                    self._render(art_id, original.convert("RGB"), *wanted, art["mat_width"], art["mat_color"])
                self.path_for(art_id, "plain").unlink(missing_ok=True)
            return art

    def _render(self, art_id, image, fit, x, y, zoom=1.0, mat_width=0.0, mat_color="#e9e2d7"):
        display = self._compose(image, fit, x, y, zoom, mat_width, mat_color)
        self.set_state("rendered:" + art_id, [fit, x, y, zoom])  # what the stored pictures show: see ensure_framing
        self.path_for(art_id, "tile").unlink(missing_ok=True)  # stale framing; tile() makes it again
        for variant, size in (("display", SIZE), ("thumb", (800, 450))):
            output = io.BytesIO()
            display.resize(size, Image.Resampling.LANCZOS).save(output, "JPEG", quality=90)
            private_write(self.path_for(art_id, variant), output.getvalue())

    @staticmethod
    def _compose(image, fit, x, y, zoom, mat_width, mat_color):
        border = round(SIZE[1] * mat_width)
        inner = (SIZE[0] - 2 * border, SIZE[1] - 2 * border)
        scale, fitted_size = _art_geometry(image.size, fit, zoom, border)
        width, height = min(image.width, inner[0] / scale), min(image.height, inner[1] / scale)
        left, top = (image.width - width) * x, (image.height - height) * y
        fitted = image.resize(
            fitted_size,
            Image.Resampling.LANCZOS,
            box=(left, top, min(image.width, left + width), min(image.height, top + height)),
        )
        display = Image.new("RGB", SIZE, mat_color if border else "#e9e2d7")
        art_left, art_top = (SIZE[0] - fitted.width) // 2, (SIZE[1] - fitted.height) // 2
        display.paste(fitted, (art_left, art_top))
        if border:
            _mat_edge(display, (art_left, art_top, art_left+fitted.width, art_top+fitted.height), border, mat_color)
        return display

    def _plain(self, art):
        """The painting as framed, without its mat, for TVs that never show mats.

        Rendered from the original on first use and cached until the framing changes.
        """
        path = self.path_for(art["id"], "plain")
        if not path.exists():
            with Image.open(self.path_for(art["id"], "original")) as image:
                display = self._compose(image, *self.framing(art), 0.0, art["mat_color"])
            output = io.BytesIO()
            display.save(output, "JPEG", quality=90)
            private_write(path, output.getvalue())
        return path.read_bytes()

    def keep(self, art_id):
        """Move a discovery to the owner's selection. An unknown artwork raises ValueError."""
        with self.connection() as db:
            if not db.execute("UPDATE artwork SET kind='selection' WHERE id=?", (art_id,)).rowcount:
                raise ValueError(_("Artwork was not found"))

    def unkeep(self, art_id):
        """Undo keep(): a work found automatically goes back to the discoveries, and purge() counts from now. One
        added by hand, or filed in a collection since, stays in the selection: ValueError, as for an unknown one."""
        with self.connection() as db:
            if not db.execute("UPDATE artwork SET kind='discovery' WHERE id=? AND kind='selection' "
                              "AND COALESCE(search_id,'')!='' "
                              "AND NOT EXISTS (SELECT 1 FROM collection_artworks c WHERE c.artwork_id=artwork.id)",
                              (art_id,)).rowcount:
                raise ValueError(_("Artwork was not found"))
            self._mark_shown(db, art_id)

    def mark_shown(self, art_id, now=None):
        """Record when a TV last showed this artwork. purge() counts from there."""
        with self.connection() as db:
            self._mark_shown(db, art_id, now)

    @staticmethod
    def _mark_shown(db, art_id, now=None):
        shown = (now or datetime.now(UTC)).astimezone(UTC).strftime(SHOWN_FORMAT)
        db.execute("UPDATE artwork SET shown_at=? WHERE id=?", (shown, art_id))

    def delete(self, art_id):
        """Remove an artwork: its row, its image files and the days it was chosen for. It leaves its playlists and
        its collections."""
        if not self._delete(art_id):
            raise ValueError(_("Artwork was not found"))

    def reject(self, art_id):
        """Never show again: delete a discovery and blacklist its source, with what it was about. A kept artwork
        raises ValueError."""
        if not self._delete(art_id, "kind='discovery'", blacklist=self._tags(self.get(art_id))):
            raise ValueError(_("Artwork was not found"))

    def _tags(self, art):
        """The labels of an artwork, read now: Explorer's catalogue may lose the work later."""
        from . import similar  # it reads the museums' adapters, which import this module
        from .explorer import Catalogue

        catalogue = Catalogue(self.root / "explorer")
        return similar.labels(art, catalogue if catalogue.path.is_file() else None).tags()

    def rejected_labels(self):
        """The labels of each work rejected since they are kept."""
        with self.connection() as db:
            return [json.loads(row[0]) for row in db.execute("SELECT labels FROM blacklist WHERE labels!='[]'")]

    def discard_unshown(self, art_id):
        """Delete a discovery that no TV showed and no playlist holds; any other artwork stays."""
        self._delete(art_id, "kind='discovery' AND shown_at IS NULL "
                             "AND NOT EXISTS (SELECT 1 FROM playlist_artworks p WHERE p.artwork_id=artwork.id)")

    def discard_ahead(self, art_ids):
        """Delete the works a radio made ready and no longer needs, except those shown, kept or put in a playlist
        since. Nobody saw them, so they can be found again."""
        for art_id in art_ids:
            self._delete(art_id, "kind='discovery' AND shown_at IS NULL "
                                 "AND NOT EXISTS (SELECT 1 FROM playlist_artworks p WHERE p.artwork_id=artwork.id)",
                         seen=False)

    def purge(self, now=None):
        """Delete the discoveries last shown more than KEEP_DISCOVERY ago, except those in a playlist, and those
        Discovery or a radio made ready as long ago that no TV showed. Returns their IDs."""
        cutoff = ((now or datetime.now(UTC)) - KEEP_DISCOVERY).astimezone(UTC).strftime(SHOWN_FORMAT)
        expired = (f"kind='discovery' AND (shown_at<? OR shown_at IS NULL AND "
                   f"search_id IN ('{DISCOVERY}','{RADIO}') AND created_at<?) "
                   "AND NOT EXISTS (SELECT 1 FROM playlist_artworks p WHERE p.artwork_id=artwork.id)")
        with self.connection() as db:
            found = [row[0] for row in db.execute(f"SELECT id FROM artwork WHERE {expired} ORDER BY shown_at,id", (cutoff, cutoff))]
        # _delete checks again: the owner can keep a discovery meanwhile.
        return [art_id for art_id in found if self._delete(art_id, expired, (cutoff, cutoff))]

    def _delete(self, art_id, condition="1", args=(), *, blacklist=None, seen=True):
        """``blacklist``, the labels of the artwork, also keeps its source out for ever. Without ``seen``, an
        automatic search may bring the work again."""
        with self.presentation_lock, self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            art = db.execute(f"SELECT * FROM artwork WHERE id=? AND {condition}", (art_id, *args)).fetchone()
            if art is None:
                return False
            if seen:
                self._mark_seen(db, art["source"], art["source_id"])  # a removed work is not found again
            if blacklist is not None:
                db.execute("INSERT OR IGNORE INTO blacklist(source,source_id,labels) VALUES (?,?,?)",
                           (art["source"], art["source_id"], json.dumps(blacklist)))
            for table in ("art_days", "display_art_days"):
                db.execute(f"DELETE FROM {table} WHERE artwork_id=?", (art_id,))
            # The turn stays done: its change gets no second new work.
            db.execute("UPDATE art_turns SET artwork_id=NULL WHERE artwork_id=?", (art_id,))
            db.execute("DELETE FROM state WHERE key IN (?,?)", ("art_revision:" + art_id, "rendered:" + art_id))
            # My selection's cycle, and each playlist's own (choose).
            for key, cycle in db.execute("SELECT key, value FROM state WHERE key='art_cycle' "
                                         "OR key LIKE 'art\\_cycle:%' ESCAPE '\\'").fetchall():
                left = [item for item in json.loads(cycle) if item != art_id]
                db.execute("UPDATE state SET value=? WHERE key=?", (json.dumps(left), key))
            db.execute("DELETE FROM artwork WHERE id=?", (art_id,))
            # Before the commit: a file that cannot be removed keeps the row, so a later call tries again.
            for variant in VARIANTS:
                self.path_for(art_id, variant).unlink(missing_ok=True)
            return True

    def is_blacklisted(self, source, source_id):
        """True after "Never show again". Every automatic search must skip such a work."""
        with self.connection() as db:
            query = "SELECT 1 FROM blacklist WHERE source=? AND source_id=?"
            return db.execute(query, (source, str(source_id))).fetchone() is not None

    def mark_seen(self, source, source_id):
        """Keep a work out of the saved searches, such as one that cannot be imported."""
        with self.connection() as db:
            self._mark_seen(db, source, source_id)

    @staticmethod
    def _mark_seen(db, source, source_id):
        db.execute("INSERT OR IGNORE INTO seen(source,source_id) VALUES (?,?)", (source, str(source_id)))

    def is_new(self, source, source_id):
        """True for a work that is not here, was never removed from here and is not blacklisted."""
        query = " UNION ALL ".join(f"SELECT 1 FROM {table} WHERE source=? AND source_id=?"
                                   for table in ("artwork", "seen", "blacklist"))
        with self.connection() as db:
            return db.execute(query, (source, str(source_id)) * 3).fetchone() is None

    def taken(self):
        """Every work for which is_new() is false, as (source, source_id)."""
        query = " UNION ".join(f"SELECT source, source_id FROM {table}" for table in ("artwork", "seen", "blacklist"))
        with self.connection() as db:
            return {tuple(row) for row in db.execute(query)}

    # Saved searches. The criteria and the cursor are JSON that search.py writes and reads.

    @staticmethod
    def _search_name(name):
        name = name.strip()
        if not name or len(name) > SEARCH_NAME_MAX:
            raise ValueError(_("Give the search a name up to 80 characters"))
        return name

    @staticmethod
    def _search(row):
        return {**dict(row), "providers": json.loads(row["providers"]), "criteria": json.loads(row["criteria"]),
                "cursor": json.loads(row["cursor"]) if row["cursor"] else None}

    def add_search(self, name, providers, criteria):
        """Save a search: the museums it chose (none: every enabled one) and its other criteria. Returns its ID."""
        search_id = str(uuid.uuid4())
        row = (search_id, self._search_name(name), json.dumps(list(providers)), json.dumps(criteria))
        with self.connection() as db:
            db.execute("INSERT INTO searches(id,name,providers,criteria) VALUES (?,?,?,?)", row)
        return search_id

    def searches(self):
        with self.connection() as db:
            return [self._search(row) for row in db.execute("SELECT * FROM searches ORDER BY created_at, rowid")]

    def get_search(self, search_id):
        with self.connection() as db:
            row = db.execute("SELECT * FROM searches WHERE id=?", (search_id,)).fetchone()
        if row is None:
            raise ValueError(_("Saved search was not found"))
        return self._search(row)

    def rename_search(self, search_id, name):
        self._change_search("UPDATE searches SET name=? WHERE id=?", (self._search_name(name), search_id))

    def delete_search(self, search_id):
        """Forget a saved search. The works it found stay."""
        self._change_search("DELETE FROM searches WHERE id=?", (search_id,))

    def _change_search(self, query, args):
        with self.connection() as db:
            if not db.execute(query, args).rowcount:
                raise ValueError(_("Saved search was not found"))

    def set_search_cursor(self, search_id, cursor):
        encoded = None if cursor is None else json.dumps(cursor)
        with self.connection() as db:  # a search deleted meanwhile is left alone
            db.execute("UPDATE searches SET cursor=? WHERE id=?", (encoded, search_id))

    # Themed playlists (playlists.py). A period is None or ((month, day), (month, day)), repeated each year.

    def playlist_ready(self, playlist_id):
        """Whether the playlist exists and has a work that can show now (see _playlist_rows)."""
        with self.connection() as db:
            return bool(db.execute("SELECT 1 FROM playlists WHERE id=?", (playlist_id,)).fetchone()
                        and self._playlist_rows(db, playlist_id))

    @staticmethod
    def _playlist_fields(name, period):
        name = name.strip()
        if not name or len(name) > SEARCH_NAME_MAX:
            raise ValueError(_("Give the playlist a name up to 80 characters"))
        if period is None:
            return name, None, None
        try:
            # 2000 is a leap year: 29 February is a date of the year.
            starts, ends = (date(2000, *day).strftime("%m-%d") for day in period)
        except (TypeError, ValueError):
            raise ValueError(_("Give the period two dates that exist, or none")) from None
        return name, starts, ends

    def add_playlist(self, name, period=None):
        playlist_id = str(uuid.uuid4())
        with self.connection() as db:
            db.execute("INSERT INTO playlists(id,name,starts,ends) VALUES (?,?,?,?)",
                       (playlist_id, *self._playlist_fields(name, period)))
        return playlist_id

    def playlists(self):
        """Every playlist, oldest first, with IDs, oldest first: all its "works", each once, those "added" to it
        one by one (by hand, by its searches or from Explorer), the "collections" it follows, its saved "searches"
        and the museums and themes of Explorer that feed it ("explorer": "museum:rijks", "collection:venice").

        "works" is read from the collections each time: filing an artwork changes it at once."""
        def day(value):
            return tuple(int(part) for part in value.split("-")) if value else None

        with self.connection() as db:
            found = [dict(row) for row in db.execute("SELECT * FROM playlists ORDER BY created_at, rowid")]
            for item in found:
                item.update(starts=day(item["starts"]), ends=day(item["ends"]), stopped=bool(item["stopped"]))
                for key, table, column in (("added", "playlist_artworks", "artwork_id"),
                                           ("collections", "playlist_collections", "collection_id"),
                                           ("searches", "playlist_searches", "search_id"),
                                           ("explorer", "playlist_explorer", "feed")):
                    query = f"SELECT {column} FROM {table} WHERE playlist_id=? ORDER BY rowid"
                    item[key] = [row[0] for row in db.execute(query, (item["id"],))]
                followed = [row[0] for row in db.execute(self.FOLLOWED + " ORDER BY m.rowid", (item["id"],))]
                item["works"] = list(dict.fromkeys(item["added"] + followed))
        return found

    def get_playlist(self, playlist_id):
        for item in self.playlists():
            if item["id"] == playlist_id:
                return item
        raise ValueError(_("Playlist was not found"))

    def update_playlist(self, playlist_id, name, period, searches):
        """Set a playlist's name, period and the saved searches that feed it."""
        fields = self._playlist_fields(name, period)
        with self.connection() as db:
            if not db.execute("UPDATE playlists SET name=?, starts=?, ends=? WHERE id=?",
                              (*fields, playlist_id)).rowcount:
                raise ValueError(_("Playlist was not found"))
            db.execute("DELETE FROM playlist_searches WHERE playlist_id=?", (playlist_id,))
            # A search deleted meanwhile is left out.
            db.executemany("INSERT OR IGNORE INTO playlist_searches SELECT ?, id FROM searches WHERE id=?",
                           [(playlist_id, search_id) for search_id in searches])

    def follow_collections(self, playlist_id, collection_ids):
        """Set the collections a playlist follows: it plays their works, whatever comes in or goes out later."""
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute("SELECT 1 FROM playlists WHERE id=?", (playlist_id,)).fetchone():
                raise ValueError(_("Playlist was not found"))
            db.execute("DELETE FROM playlist_collections WHERE playlist_id=?", (playlist_id,))
            # A collection deleted meanwhile is left out.
            db.executemany("INSERT OR IGNORE INTO playlist_collections SELECT ?, id FROM collections WHERE id=?",
                           [(playlist_id, collection_id) for collection_id in collection_ids])

    def follow_explorer(self, playlist_id, feeds):
        """Set the museums and themes of Explorer that feed a playlist. The works they brought stay in it."""
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute("SELECT 1 FROM playlists WHERE id=?", (playlist_id,)).fetchone():
                raise ValueError(_("Playlist was not found"))
            db.execute("DELETE FROM playlist_explorer WHERE playlist_id=?", (playlist_id,))
            db.executemany("INSERT OR IGNORE INTO playlist_explorer VALUES (?,?)",
                           [(playlist_id, feed) for feed in feeds])

    def set_playlist_stopped(self, playlist_id, stopped):
        """Switch a playlist off (it plays in no case, even during its dates) or back on."""
        with self.connection() as db:
            if not db.execute("UPDATE playlists SET stopped=? WHERE id=?", (int(bool(stopped)), playlist_id)).rowcount:
                raise ValueError(_("Playlist was not found"))

    def delete_playlist(self, playlist_id):
        """Forget a playlist. Its works, its collections and its saved searches stay."""
        with self.connection() as db:
            if not db.execute("DELETE FROM playlists WHERE id=?", (playlist_id,)).rowcount:
                raise ValueError(_("Playlist was not found"))

    def has_playlist(self, playlist_id):
        with self.connection() as db:
            return bool(db.execute("SELECT 1 FROM playlists WHERE id=?", (playlist_id,)).fetchone())

    def add_to_playlist(self, playlist_id, art_ids, *, ready=False):
        """Put artworks in a playlist. An artwork or a playlist removed meanwhile is left out. With ``ready``,
        a discovery plays in it without having been shown first. Returns how many were added."""
        with self.connection() as db:
            return db.executemany("INSERT OR IGNORE INTO playlist_artworks(playlist_id,artwork_id,ready) "
                           "SELECT p.id, a.id, ? FROM playlists p, artwork a WHERE p.id=? AND a.id=?",
                           [(int(ready), playlist_id, art_id) for art_id in art_ids]).rowcount

    def remove_from_playlist(self, playlist_id, art_id):
        with self.connection() as db:
            query = "DELETE FROM playlist_artworks WHERE playlist_id=? AND artwork_id=?"
            db.execute(query, (playlist_id, art_id))

    # Collections: where the household files its kept artworks. An artwork is in none, one or several of them.
    # A collection never plays by itself: a playlist follows it (follow_collections). Neither emptying nor deleting
    # one deletes an artwork.

    @staticmethod
    def _collection_name(name):
        name = " ".join(name.split())
        if not name or len(name) > COLLECTION_NAME_MAX:
            raise ValueError(_("Give the collection a name up to 80 characters"))
        return name

    @staticmethod
    def _fold(name):
        """What two spellings of one name share. SQLite's NOCASE knows only ASCII: « É » and « é » would differ."""
        return unicodedata.normalize("NFC", unicodedata.normalize("NFC", name).casefold())

    def _named_collection(self, db, name):
        """The ID of the collection that has this name now, whatever its case, or None."""
        wanted = self._fold(name)
        return next((row["id"] for row in db.execute("SELECT id, name FROM collections")
                     if self._fold(row["name"]) == wanted), None)

    def add_collection(self, name, *, reuse=False):
        """Create an empty collection. A name already taken, whatever its case, raises ValueError, or with ``reuse``
        gives the collection that has it. Returns its ID."""
        name, collection_id = self._collection_name(name), str(uuid.uuid4())
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")  # no other name can come between the check and the insert
            if taken := self._named_collection(db, name):
                if reuse:
                    return taken
                raise ValueError(_("Another collection already has this name"))
            db.execute("INSERT INTO collections(id,name) VALUES (?,?)", (collection_id, name))
        return collection_id

    def collection_for(self, name):
        """The ID of the collection an application calls ``name``, created when there is none.

        The first such name becomes the collection's key and never changes: after someone renames the
        collection, the application still finds it. The key wins over the name of another collection.
        """
        name = self._collection_name(name)
        key = self._fold(name)
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT id FROM collections WHERE key=?", (key,)).fetchone()
            if row:
                return row["id"]
            collection_id = self._named_collection(db, name)
            if collection_id:
                db.execute("UPDATE collections SET key=? WHERE id=? AND key IS NULL", (key, collection_id))
                return collection_id
            collection_id = str(uuid.uuid4())
            db.execute("INSERT INTO collections(id,name,key) VALUES (?,?,?)", (collection_id, name, key))
            return collection_id

    def collections(self):
        """Every collection, oldest first, with how many artworks it holds (``count``)."""
        with self.connection() as db:
            return [dict(row) for row in db.execute(
                "SELECT c.*, (SELECT COUNT(*) FROM collection_artworks m WHERE m.collection_id=c.id) AS count "
                "FROM collections c ORDER BY c.created_at, c.rowid")]

    def collection_works(self, collection_id):
        """The artworks of a collection, newest first, as all() lists them."""
        with self.connection() as db:
            self._require_collection(db, collection_id)
            return [dict(row) for row in db.execute(
                "SELECT a.* FROM collection_artworks m JOIN artwork a ON a.id=m.artwork_id WHERE m.collection_id=? "
                "ORDER BY a.created_at DESC, a.id", (collection_id,))]

    def works_without_collection(self):
        """The kept artworks that are in no collection, newest first. Discoveries are not kept, so not listed."""
        with self.connection() as db:
            return [dict(row) for row in db.execute(
                "SELECT * FROM artwork WHERE kind='selection' "
                "AND id NOT IN (SELECT artwork_id FROM collection_artworks) ORDER BY created_at DESC, id")]

    @staticmethod
    def _require_collection(db, collection_id):
        if not db.execute("SELECT 1 FROM collections WHERE id=?", (collection_id,)).fetchone():
            raise ValueError(_("Collection was not found"))

    def rename_collection(self, collection_id, name):
        """Change a collection's name, not its key. A name another collection has raises ValueError."""
        name = self._collection_name(name)
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            self._require_collection(db, collection_id)
            if self._named_collection(db, name) not in (None, collection_id):
                raise ValueError(_("Another collection already has this name"))
            db.execute("UPDATE collections SET name=? WHERE id=?", (name, collection_id))

    def delete_collection(self, collection_id):
        """Forget a collection. Its artworks stay, in their other collections too. No playlist follows it any more."""
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            self._require_collection(db, collection_id)
            db.execute("DELETE FROM collections WHERE id=?", (collection_id,))

    def add_to_collection(self, collection_id, art_ids):
        """File artworks in a collection; their other collections keep them. A discovery is kept, as keep() does,
        or purge() would delete a filed artwork. An artwork removed meanwhile is left out. Returns how many
        were added."""
        art_ids = list(art_ids)
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            self._require_collection(db, collection_id)
            db.executemany("UPDATE artwork SET kind='selection' WHERE id=?", [(art_id,) for art_id in art_ids])
            return db.executemany("INSERT OR IGNORE INTO collection_artworks(collection_id,artwork_id) "
                                  "SELECT ?, id FROM artwork WHERE id=?",
                                  [(collection_id, art_id) for art_id in art_ids]).rowcount

    def remove_from_collection(self, collection_id, art_id):
        """Take an artwork out of a collection. It stays in Your artwork and in its other collections."""
        with self.connection() as db:
            db.execute("DELETE FROM collection_artworks WHERE collection_id=? AND artwork_id=?",
                       (collection_id, art_id))

    def revision(self, art_id):
        """How many times the framing was saved. It changes whenever the artwork's pictures can change."""
        return self.state("art_revision:" + art_id, 0)

    def tile(self, art_id):
        """The framed painting at TILE_SIZE, and its revision. Made on first use and cached until the framing changes.

        Raises ValueError for an unknown artwork, and OSError without any picture to make it from.
        """
        with self.presentation_lock:
            art = self.ensure_framing(art_id)
            path = self.path_for(art_id, "tile")
            if not path.exists():
                data = self._display(art)  # may rebuild the display, which removes the tile
                with Image.open(io.BytesIO(data)) as display:
                    output = io.BytesIO()
                    display.resize(TILE_SIZE, Image.Resampling.LANCZOS).save(output, "JPEG", quality=90)
                private_write(path, output.getvalue())
            return path.read_bytes(), self.revision(art_id)

    def picture(self, art_id):
        """The whole picture, neither cropped nor matted, within PICTURE_SIZE and never enlarged, and the artwork's
        revision. Made from the original on first use; an original that already fits is given as it is.

        Raises ValueError for an unknown artwork, and OSError without its original.
        """
        with self.presentation_lock:
            self.get(art_id)
            path = self.path_for(art_id, "picture")
            if not path.exists():
                original = self.path_for(art_id, "original")
                with Image.open(original) as image:
                    if image.width <= PICTURE_SIZE[0] and image.height <= PICTURE_SIZE[1]:
                        return original.read_bytes(), self.revision(art_id)
                    image.thumbnail(PICTURE_SIZE, Image.Resampling.LANCZOS)
                    output = io.BytesIO()
                    image.save(output, "JPEG", quality=90)
                private_write(path, output.getvalue())
            return path.read_bytes(), self.revision(art_id)

    def selection(self, after=None, limit=24, kind="selection"):
        """My selection (the selected artworks) or, with kind="discovery", every discovery: newest first, as the
        Artwork page lists them. `after` is the last ID of the page before; it still counts when that artwork has
        left the list. An unknown ID raises ValueError."""
        where = "kind='discovery'" if kind == "discovery" else "selected=1 AND kind='selection'"
        args = ()
        if after is not None:
            mark = self.get(after)["created_at"]
            where, args = where + " AND (created_at<? OR created_at=? AND id>?)", (mark, mark, after)
        with self.connection() as db:
            query = f"SELECT * FROM artwork WHERE {where} ORDER BY created_at DESC, id LIMIT ?"
            return [dict(row) for row in db.execute(query, (*args, limit))]

    def set_paused(self, art_ids, paused: bool) -> int:
        """Pause artworks, or put them back: a paused one (selected = 0) is never picked to show by itself. Its
        playlists, collections and pictures stay as they are. Returns how many artworks there were."""
        art_ids = list(art_ids)
        with self.connection() as db:
            return db.execute(f"UPDATE artwork SET selected=? WHERE id IN ({','.join('?' * len(art_ids))})",
                              (not paused, *art_ids)).rowcount

    def update(self, art_id, *, selected: bool | None = None, fit: str, x: float, y: float, zoom: float | None = None,
               mat_width: float | None = None, mat_color: str | None = None):
        with self.presentation_lock:
            return self._update(art_id, selected=selected, fit=fit, x=x, y=y, zoom=zoom, mat_width=mat_width, mat_color=mat_color)

    def _update(self, art_id, *, selected, fit, x, y, zoom, mat_width, mat_color):
        current = self.get(art_id)
        zoom = self.framing(current)[3] if zoom is None else zoom
        mat_width = current["mat_width"] if mat_width is None else mat_width
        mat_color = current["mat_color"] if mat_color is None else mat_color
        if fit not in {"contain", "crop"} or not 0 <= x <= 1 or not 0 <= y <= 1 or not 1 <= zoom <= 1.5:
            raise ValueError(_("Invalid fitting options"))
        if not 0 <= mat_width <= 0.1 or not isinstance(mat_color, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", mat_color):
            raise ValueError(_("Choose a mat from 0–10% and a six-digit hex color"))
        mat_color = mat_color.lower()
        # Framing the artwork shows today is not a choice: only a different one is set by hand.
        manual = current["fit_manual"] or (fit, x, y, zoom) != self.framing(current)
        with Image.open(self.path_for(art_id, "original")) as image:
            self._render(art_id, image, fit, x, y, zoom, mat_width, mat_color)
        self.path_for(art_id, "plain").unlink(missing_ok=True)  # stale framing
        with self.connection() as db:
            db.execute(
                "UPDATE artwork SET selected=COALESCE(?,selected),fit=?,focal_x=?,focal_y=?,zoom=?,mat_width=?,mat_color=?,fit_manual=? WHERE id=?",
                (selected, fit, x, y, zoom, mat_width, mat_color, int(bool(manual)), art_id),
            )
            key = "art_revision:" + art_id
            row = db.execute("SELECT value FROM state WHERE key=?", (key,)).fetchone()
            revision = json.loads(row[0]) + 1 if row else 1
            db.execute(
                "INSERT INTO state(key,value) VALUES (?,?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, json.dumps(revision)),
            )

    def presentation(self, art_id, *, mat=True):
        # Autosave and capture must agree on both the image and its opening.
        with self.presentation_lock:
            art = self.ensure_framing(art_id)
            viewport = None
            border = round(SIZE[1] * art["mat_width"])
            if border and not mat:
                return art, self._plain(art), None
            if border:
                framing = self.framing(art)
                with Image.open(self.path_for(art_id, "original")) as original:
                    _scale, (width, height) = _art_geometry(original.size, framing[0], framing[3], border)
                viewport = {"x": (SIZE[0]-width)//2, "y": (SIZE[1]-height)//2, "width": width, "height": height}
            return art, self._display(art), viewport

    def _display(self, art):
        """The framed painting at 3840×2160. A missing or wrong-size file is rebuilt from the original once.

        Call it under presentation_lock. Without the original it raises OSError.
        """
        path = self.path_for(art["id"])
        try:
            data = path.read_bytes()
            with Image.open(io.BytesIO(data)) as image:
                if image.size == SIZE:
                    return data
        except (OSError, ValueError, Image.DecompressionBombError):
            pass
        with Image.open(self.path_for(art["id"], "original")) as original:
            self._render(art["id"], original.convert("RGB"), *self.framing(art), art["mat_width"], art["mat_color"])
        return path.read_bytes()

    # The turns of the daily artwork: which source each day has, and the discovery made ready for it.

    def art_turn(self, day, *, display_id="main"):
        with self.connection() as db:
            row = db.execute("SELECT * FROM art_turns WHERE display_id=? AND day=?", (display_id, day)).fetchone()
            return dict(row) if row else None

    def turns_of(self, art_id, *, display_id="main"):
        """The turns of this TV that this artwork was made ready for."""
        with self.connection() as db:
            return [dict(row) for row in db.execute(
                "SELECT * FROM art_turns WHERE display_id=? AND artwork_id=? ORDER BY day", (display_id, art_id))]

    def previous_art_source(self, day, *, display_id="main"):
        """The source of the last turn before this day, or None."""
        query = "SELECT source FROM art_turns WHERE display_id=? AND day<? ORDER BY day DESC LIMIT 1"
        with self.connection() as db:
            row = db.execute(query, (display_id, day)).fetchone()
            return row[0] if row else None

    def previous_via(self, playlist_id, day, *, display_id="main"):
        """What this playlist's last prepared turn before this day showed (playlists.WORKS, a search or a feed of Explorer),
        or None."""
        query = ("SELECT via FROM art_turns WHERE display_id=? AND source=? AND day<? AND via IS NOT NULL "
                 "ORDER BY day DESC LIMIT 1")
        with self.connection() as db:
            row = db.execute(query, (display_id, playlist_id, day)).fetchone()
            return row[0] if row else None

    @staticmethod
    def _may_choose(row):
        """Whether Art Frames may still show by itself a work it made ready, maybe before the rule knew its title."""
        from .providers.content import hurtful  # the providers import this module

        return not hurtful({"title": row["title"]})

    def unshown_discovery(self, search_id, day, *, display_id="main"):
        """A discovery of this search made ready for an earlier day of this TV and never shown, or None."""
        query = ("SELECT a.id, a.title FROM art_turns t JOIN artwork a ON a.id=t.artwork_id WHERE t.display_id=? "
                 "AND t.day<? AND a.search_id=? AND a.kind='discovery' AND a.selected=1 AND a.shown_at IS NULL ORDER BY t.day")
        with self.connection() as db:
            rows = db.execute(query, (display_id, day, search_id))
            return next((row["id"] for row in rows if self._may_choose(row)), None)

    def spare_discovery(self, now: str):
        """A work Discovery made ready that no TV showed, and that no change from ``now`` (an art period) on waits
        for, on any TV; or None. The oldest first, but none that purge() is about to delete."""
        limit = (datetime.now(UTC) - KEEP_DISCOVERY + timedelta(days=2)).strftime(SHOWN_FORMAT)
        with self.connection() as db:
            # A turn's key ends with its period: "2026-12-27", "block:discovery:2026-12-27T06:00".
            waited = {row["artwork_id"] for row in db.execute(
                "SELECT day, artwork_id FROM art_turns WHERE source=? AND artwork_id IS NOT NULL", (DISCOVERY,))
                if row["day"].rpartition(f":{DISCOVERY}:")[2] >= now}
            return next((row["id"] for row in db.execute(
                "SELECT id, title FROM artwork WHERE search_id=? AND kind='discovery' AND selected=1 AND shown_at IS NULL "
                "AND created_at>? ORDER BY rowid", (DISCOVERY, limit))
                if row["id"] not in waited and self._may_choose(row)), None)

    def suggested(self, limit=100):
        """The last works Discovery brought that are still here, the last one at the end, as similar.near() takes
        them in ``after``."""
        with self.connection() as db:
            rows = db.execute("SELECT * FROM artwork WHERE search_id=? ORDER BY rowid DESC LIMIT ?",
                              (DISCOVERY, limit)).fetchall()
        return [{**dict(row), "start": row["close_to"], "aside": row["reason"].startswith("aside:")}
                for row in reversed(rows)]

    def has_selection(self):
        """Whether My selection has a work that can show."""
        with self.connection() as db:
            return db.execute("SELECT 1 FROM artwork WHERE selected=1 AND kind='selection' LIMIT 1").fetchone() is not None

    def is_chosen(self, day, *, display_id="main"):
        """True once this day has its artwork on this TV."""
        table, scope, args = self._days(day, display_id)
        with self.connection() as db:
            return db.execute(f"SELECT 1 FROM {table} d WHERE d.day=?{scope}", args).fetchone() is not None

    def forget_art(self, day, *, display_id="main"):
        """Forget what this TV was given for ``day`` and later, so it is chosen again. A held playlist's
        own choices stay."""
        table, scope, args = self._days(day, display_id)
        with self.connection() as db:
            db.execute(f"DELETE FROM {table} AS d WHERE d.day>=? AND d.day NOT LIKE 'hold:%'{scope}", args)
            db.execute("DELETE FROM art_turns WHERE display_id=? AND day>=? AND day NOT LIKE 'hold:%'",
                       (display_id, day))

    def drop_choice(self, day, *, display_id="main"):
        """Forget the artwork chosen for this one day, not its turn: choose() then takes the work made ready for it."""
        table, scope, args = self._days(day, display_id)
        with self.connection() as db:
            db.execute(f"DELETE FROM {table} AS d WHERE d.day=?{scope}", args)

    def set_art_turn(self, day, source, *, via=None, artwork_id=None, done=False, tried_at=None,
                     display_id="main"):
        with self.connection() as db:
            db.execute(
                "INSERT INTO art_turns(display_id,day,source,via,artwork_id,done,tried_at) "
                "VALUES (?,?,?,?,?,?,?) "
                "ON CONFLICT(display_id,day) DO UPDATE SET source=excluded.source, via=excluded.via, "
                "artwork_id=excluded.artwork_id, done=excluded.done, tried_at=excluded.tried_at",
                (display_id, day, source, via, artwork_id, done, tried_at),
            )

    @staticmethod
    def _days(day, display_id):
        """The table of daily choices of this TV, with the condition and the values that pick one day."""
        if display_id == "main":
            return "art_days", "", (day,)
        return "display_art_days", " AND d.display_id=?", (day, display_id)

    def choose(self, day: str, order="shuffle", *, display_id="main", playlist=None, season=False,
               discovery=False):
        """The day's artwork for a TV: the discovery made ready for it, else a work of My selection.
        A discovery shows only on the day it was made ready for.

        With ``playlist``, the day's work is one of that playlist's: the one made ready, else one of its own
        works, else one of its discoveries already shown; My selection only while it has none. In its
        ``season``, a work chosen earlier for the day gives way to the playlist's.

        With ``discovery``, the day is Discovery's: the work made ready for it shows as soon as it is there, also
        in place of the one that stood in. Without any and with My selection empty, a discovery already shown does.
        """
        table, scope, args = self._days(day, display_id)
        query = f"SELECT a.* FROM {table} d JOIN artwork a ON a.id=d.artwork_id WHERE d.day=? AND a.selected=1{scope}"
        ready = ("SELECT a.* FROM art_turns t JOIN artwork a ON a.id=t.artwork_id WHERE t.display_id=? AND t.day=? "
                 "AND a.selected=1 AND (a.kind='selection' OR a.shown_at IS NULL)")
        pool_query = "SELECT * FROM artwork WHERE selected=1 AND kind='selection'"
        shown_before = f"SELECT * FROM artwork WHERE selected=1 AND search_id='{DISCOVERY}' AND shown_at IS NOT NULL"
        with self.connection() as db:
            def stands(current):
                if current and discovery:
                    waiting = db.execute(ready, (display_id, day)).fetchone()
                    return waiting is None or waiting["id"] == current["id"]
                if not (current and playlist and season):
                    return bool(current)
                mine = {row["id"] for row in self._playlist_rows(db, playlist)}
                return current["id"] in mine or not (mine or db.execute(ready, (display_id, day)).fetchone())

            # Most calls only read; take the write lock only when a choice must be made.
            current = db.execute(query, args).fetchone()
            if stands(current):
                return dict(current)
            if not (db.execute(ready, (display_id, day)).fetchone() or db.execute(pool_query).fetchone()
                    or playlist and self._playlist_rows(db, playlist) or discovery and db.execute(shown_before).fetchone()):
                return None
            db.execute("BEGIN IMMEDIATE")
            current = db.execute(query, args).fetchone()
            if stands(current):
                return dict(current)
            prepared = db.execute(ready, (display_id, day)).fetchone()
            if prepared:
                self._record_choice(db, table, day, display_id, prepared)
                return dict(prepared)
            candidates, cycle_key = [], "art_cycle"
            if playlist:
                candidates = self._playlist_rows(db, playlist)
                candidates = [row for row in candidates if row["kind"] == "selection"] or candidates
                if candidates:
                    cycle_key = "art_cycle:" + playlist
            candidates = candidates or db.execute(pool_query + " ORDER BY created_at,id").fetchall()
            if not candidates and discovery:
                candidates = db.execute(shown_before + " ORDER BY created_at,id").fetchall()
            if not candidates:
                return None
            previous = db.execute(
                f"SELECT d.artwork_id FROM {table} d WHERE d.day<?{scope} ORDER BY d.day DESC LIMIT 1", args
            ).fetchone()
            assigned = {row[0] for row in db.execute(
                "SELECT artwork_id FROM art_days WHERE day=? UNION SELECT artwork_id FROM display_art_days WHERE day=? AND display_id!=?",
                (day, day, display_id),
            )}
            available = [row for row in candidates if row["id"] not in assigned] or candidates
            stored_cycle = db.execute("SELECT value FROM state WHERE key=?", (cycle_key,)).fetchone()
            cycle = json.loads(stored_cycle[0]) if stored_cycle else []
            selected = {row["id"] for row in candidates}
            cycle = [art_id for art_id in cycle if art_id in selected]
            pool = [row for row in available if row["id"] not in cycle]
            if not pool:
                cycle = []
                pool = list(available)
            if previous and len(pool) > 1:
                pool = [row for row in pool if row["id"] != previous[0]]
            picked = secrets.choice(pool) if order == "shuffle" else pool[0]
            cycle.append(picked["id"])
            db.execute(
                "INSERT INTO state(key,value) VALUES (?,?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (cycle_key, json.dumps(cycle)),
            )
            self._record_choice(db, table, day, display_id, picked)
            return dict(picked)

    # The artworks of the collections a playlist follows. An artwork in two of these collections comes twice.
    FOLLOWED = ("SELECT m.artwork_id FROM playlist_collections f "
                "JOIN collection_artworks m ON m.collection_id=f.collection_id WHERE f.playlist_id=?")

    def _playlist_rows(self, db, playlist_id):
        """The playlist's works that can show, each once: its own, those of the collections it follows, its
        discoveries a TV already showed and those added ready to play."""
        return db.execute(
            "SELECT a.* FROM artwork a LEFT JOIN playlist_artworks p ON p.artwork_id=a.id AND p.playlist_id=? "
            "WHERE a.selected=1 AND (p.artwork_id IS NOT NULL AND "
            "(a.kind='selection' OR a.shown_at IS NOT NULL OR p.ready) "
            f"OR a.id IN ({self.FOLLOWED})) ORDER BY a.created_at, a.id",
            (playlist_id, playlist_id),
        ).fetchall()

    def _record_choice(self, db, table, day, display_id, art):
        if art["kind"] == "discovery":
            self._mark_shown(db, art["id"])
        if table == "art_days":
            db.execute(
                "INSERT INTO art_days(day,artwork_id) VALUES (?,?) ON CONFLICT(day) DO UPDATE SET artwork_id=excluded.artwork_id",
                (day, art["id"]),
            )
        else:
            db.execute(
                "INSERT INTO display_art_days(display_id,day,artwork_id) VALUES (?,?,?) ON CONFLICT(display_id,day) DO UPDATE SET artwork_id=excluded.artwork_id",
                (display_id, day, art["id"]),
            )

    def state(self, key, default=None):
        with self.connection() as db:
            row = db.execute("SELECT value FROM state WHERE key=?", (key,)).fetchone()
            return json.loads(row[0]) if row else default

    def set_state(self, key, value):
        encoded = json.dumps(value)
        with self.connection() as db:
            row = db.execute("SELECT value FROM state WHERE key=?", (key,)).fetchone()
            if row and row[0] == encoded:
                return  # the scheduler repeats unchanged status every 30 s
            db.execute(
                "INSERT INTO state(key,value) VALUES (?,?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, encoded),
            )

    def delete_state(self, key):
        with self.connection() as db:
            if db.execute("SELECT 1 FROM state WHERE key=?", (key,)).fetchone():
                db.execute("DELETE FROM state WHERE key=?", (key,))
