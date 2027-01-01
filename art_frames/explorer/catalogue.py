"""The local catalogue: one SQLite file and one folder of thumbnails, under the data folder's ``explorer``.

It is apart from the library's catalog because it can be lost: deleting it only means filling it again. It keeps
every work read, with what the search filters say of it (4K, licence, subjects, sensitive content), and applies
them when it is browsed: a household that changes its content filter has nothing to download again.

``begin()``, ``save()`` and ``fail()`` are the filler's. Each step of a listing is saved in one transaction with
the place it reached, so a restart goes on from there.
"""

from __future__ import annotations

import json
import logging
import re
import secrets
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path

from ..config import private_write
from ..providers.base import CATEGORIES as SENSITIVE
from ..providers.base import STRICT, WORK_TYPES, covers_4k
from ..providers.content import flags, hurtful, screen
from . import rules

SCHEMA = 1  # another number in the file: it is deleted and filled again
DAY = 86_400
TRIES, TRY_AGAIN, TRY_LATER = 5, 20 * 3600, 28 * DAY  # of a thumbnail: each night, then each month
BLOCK = 4096  # what a file takes on disk at least
PAGE = 48

log = logging.getLogger(__name__)

TEXT = ("title", "artist", "year", "work_type", "era", "license", "rights", "source_url", "image", "thumb",
        "department", "classification")
COLUMNS = ("source", "source_id", *TEXT, "width", "height", "begin_year", "end_year", "highlight", "subjects",
           "small", "doubts", *SENSITIVE, "category", "epoch", "seen")

TABLES = """
CREATE TABLE IF NOT EXISTS work(
    id INTEGER PRIMARY KEY, source TEXT NOT NULL, source_id TEXT NOT NULL,
    title TEXT NOT NULL, artist TEXT NOT NULL, year TEXT NOT NULL, begin_year INTEGER, end_year INTEGER,
    work_type TEXT, era TEXT, category TEXT, epoch TEXT, department TEXT NOT NULL, classification TEXT NOT NULL,
    highlight INTEGER NOT NULL, subjects TEXT NOT NULL, license TEXT, rights TEXT NOT NULL,
    width INTEGER, height INTEGER, image TEXT NOT NULL, thumb TEXT NOT NULL, source_url TEXT NOT NULL,
    small TEXT NOT NULL,           -- the address the stored thumbnail is made from
    doubts TEXT NOT NULL,          -- why no filter setting can show it ("4k", "size"…); empty or "content" alone: see _shown()
    nudity INTEGER NOT NULL, violence INTEGER NOT NULL,
    seen INTEGER NOT NULL,         -- the last complete listing that had it
    thumb_bytes INTEGER,           -- of the stored thumbnail; NULL: not stored
    thumb_tries INTEGER NOT NULL DEFAULT 0, thumb_tried REAL NOT NULL DEFAULT 0,
    UNIQUE(source, source_id)
);
CREATE INDEX IF NOT EXISTS work_shown ON work(source, doubts, thumb_bytes);
-- All that browsing asks of a work: it counts and sorts tens of thousands of them without reading their rows.
CREATE INDEX IF NOT EXISTS work_browsed ON work(source, highlight DESC, id, doubts, work_type, nudity, violence, category,
    epoch, department, width, height, thumb_bytes) WHERE thumb_bytes IS NOT NULL;
CREATE TABLE IF NOT EXISTS work_category(
    category TEXT NOT NULL, work_id INTEGER NOT NULL REFERENCES work(id) ON DELETE CASCADE,
    PRIMARY KEY(category, work_id)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS work_category_work ON work_category(work_id);
CREATE TABLE IF NOT EXISTS work_collection(
    collection TEXT NOT NULL, work_id INTEGER NOT NULL REFERENCES work(id) ON DELETE CASCADE,
    PRIMARY KEY(collection, work_id)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS work_collection_work ON work_collection(work_id);
CREATE TABLE IF NOT EXISTS queue(  -- objects listed but not read yet
    source TEXT NOT NULL, source_id TEXT NOT NULL, tries INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(source, source_id)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS progress(
    source TEXT PRIMARY KEY,
    cursor TEXT,                        -- where the listing under way is; NULL: none is
    complete INTEGER NOT NULL DEFAULT 0,  -- 1: it lists the whole collection, 0: only what changed
    run INTEGER NOT NULL DEFAULT 0,       -- how many complete listings were started
    since REAL NOT NULL DEFAULT 0,        -- what changed since then is being listed
    started_at REAL NOT NULL DEFAULT 0, listed_at REAL NOT NULL DEFAULT 0, complete_at REAL NOT NULL DEFAULT 0,
    errors INTEGER NOT NULL DEFAULT 0, error TEXT NOT NULL DEFAULT '', retry_at REAL NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""


BROWSED = "work w INDEXED BY work_browsed"  # for a query whose condition is _where()'s


def _shown(content, prefix="", *, described=False):
    """The SQL condition of a work the content filter lets through, after its doubts. A person who browses also sees
    the works whose only doubt is "content": their museum gives no subject, and their title was read all the same.
    ``described`` leaves them out: what the app chooses by itself, and the counts of those choices, must ask it."""
    hidden = []
    for kind in WORK_TYPES:
        for category in SENSITIVE:
            if category in content.excluded(kind):
                hidden.append(f"({prefix}work_type='{kind}' AND {prefix}{category})")
    doubts = f"{prefix}doubts=''" if described else f"{prefix}doubts IN ('','content')"
    return doubts + (f" AND NOT ({' OR '.join(hidden)})" if hidden else "")


# A playlist can be fed by a museum or a theme. Its "feed" is written as in Explorer's address: "museum:rijks" or
# "collection:venice".
FEED_ORIENTATION = "landscape"  # as the works a playlist's keywords find: they fill the screen


def is_feed(text):
    return str(text).partition(":")[0] in ("museum", "collection")


def within(feed, enabled):
    """The filters of browse() for the works of a feed, among the museums ``enabled``."""
    by, _colon, key = feed.partition(":")
    if by == "museum":
        return {"sources": [key] if key in enabled else []}
    return {"sources": list(enabled), "collection": key}


class Catalogue:
    def __init__(self, root: Path):
        self.root = Path(root)
        self.path = self.root / "index.sqlite3"
        self.thumbs = self.root / "thumbs"
        self._ready = False

    # The file

    def _open(self):
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        with closing(sqlite3.connect(self.path, timeout=15)) as db:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version not in (0, SCHEMA):
                raise sqlite3.DatabaseError("another schema")
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(TABLES + f"PRAGMA user_version={SCHEMA};")
        self.path.chmod(0o600)

    def _prepare(self):
        if self._ready and self.path.is_file():
            return
        try:
            self._open()
        except sqlite3.OperationalError:  # locked, or no room: the file itself may be fine
            raise
        except sqlite3.DatabaseError as error:
            log.warning("The Explorer catalogue could not be read (%s): it will be filled again", error)
            for suffix in ("", "-wal", "-shm"):
                self.path.with_name(self.path.name + suffix).unlink(missing_ok=True)
            self._open()
        self._ready = True

    @contextmanager
    def connection(self):
        self._prepare()
        with closing(sqlite3.connect(self.path, timeout=15)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            with db:
                yield db

    # Browsing

    def browse(self, *, content=STRICT, sources=None, category=None, epoch=None, collection=None, department=None,
               work_type=None, orientation=None, offset=0, limit=PAGE):
        """One page of works whose thumbnail is stored, the museums taking turns and each museum's best known
        works first. ``category`` "other" asks for those that have none; in any other, the works it is the main
        category of come before those that only show some of it."""
        where, values = self._where(content, sources, category, epoch, collection, department, work_type, orientation)
        aside = "w.category IS NOT ?" if category in rules.CATEGORIES else "0"
        main = [category] * 2 if category in rules.CATEGORIES else []
        with self.connection() as db:
            rows = db.execute(
                f"""SELECT work.* FROM (
                        SELECT w.id, w.source, {aside} AS aside, ROW_NUMBER() OVER (
                            PARTITION BY source, {aside} ORDER BY highlight DESC, id) AS turn
                        FROM {BROWSED} WHERE {where}
                        ORDER BY aside, turn, source LIMIT ? OFFSET ?) page
                    JOIN work ON work.id=page.id ORDER BY page.aside, page.turn, page.source""",
                (*main, *values, limit, offset)).fetchall()
        return [self._work(row) for row in rows]

    def count(self, *, content=STRICT, sources=None, category=None, epoch=None, collection=None, department=None,
              work_type=None, orientation=None, described=False):
        """How many works browse() has; with ``described``, how many of them the app may choose by itself."""
        where, values = self._where(content, sources, category, epoch, collection, department, work_type, orientation,
                                    described=described)
        with self.connection() as db:
            return db.execute(f"SELECT COUNT(*) FROM {BROWSED} WHERE {where}", values).fetchone()[0]

    def pick(self, feed, enabled, is_new, *, content=STRICT):
        """A work of a feed, at random among those for which ``is_new(source, source_id)`` holds, as {"source",
        "source_id"}; None when there is none. Never one that content.hurtful() leaves out, nor one its museum does not
        describe: nobody chose it."""
        where, values = self._where(content, orientation=FEED_ORIENTATION, described=True, **within(feed, enabled))
        with self.connection() as db:
            rows = db.execute(f"SELECT w.source, w.source_id, w.title, w.subjects FROM work w WHERE {where}", values).fetchall()
        secrets.SystemRandom().shuffle(rows)
        return next(({"source": row["source"], "source_id": row["source_id"]} for row in rows
                     if is_new(row["source"], row["source_id"]) and not hurtful(self._work(row))), None)

    def suggestible(self, *, content=STRICT, sources=None):
        """Every work that can be suggested, for similar.py: [(work, its categories, its themes)], without those that
        content.hurtful() leaves out or that their museum does not describe. The categories are in the order of
        rules.CATEGORIES, after the main one."""
        where, values = self._where(content, sources, orientation=FEED_ORIENTATION, described=True)
        with self.connection() as db:
            filed, themes = {}, {}
            for key, work_id in db.execute("SELECT category, work_id FROM work_category"):
                filed.setdefault(work_id, []).append(key)
            for key, work_id in db.execute("SELECT collection, work_id FROM work_collection"):
                themes.setdefault(work_id, []).append(key)
            rows = db.execute("SELECT id, source, source_id, title, artist, year, work_type, era, category, epoch, "
                              f"department, subjects FROM work w WHERE {where} ORDER BY id", values).fetchall()
        return [(work,
                 sorted(filed.get(work["id"], ()), key=lambda key: (key != work["category"], rules.CATEGORIES.index(key))),
                 themes.get(work["id"], ())) for work in map(self._work, rows) if not hurtful(work)]

    def facets(self, *, content=STRICT, sources=None, orientation=None, minimum=None, described=False):
        """How many works each museum, category, epoch, collection and museum department has to browse. A collection
        too small to be shown (``minimum``, COLLECTION_MINIMUM) is left out; "other" counts the works without a category.
        ``described``: as in count()."""
        where, values = self._where(content, sources, orientation=orientation, described=described)
        with self.connection() as db:
            categories, collections, epochs, museums = (
                self._counted(db, by, where, values) for by in ("category", "collection", "epoch", "museum"))
            other = db.execute(f"SELECT COUNT(*) FROM {BROWSED} WHERE {where} AND category IS NULL", values).fetchone()[0]
            departments = {}
            for row in db.execute(f"SELECT source, department, COUNT(*) FROM {BROWSED} WHERE {where} AND department!='' "
                                  "GROUP BY source, department ORDER BY COUNT(*) DESC, department", values):
                departments.setdefault(row[0], {})[row[1]] = row[2]
        return {
            "sources": museums,
            "categories": {**{key: categories[key] for key in rules.CATEGORIES if key in categories},
                           **({"other": other} if other else {})},
            "epochs": {key: epochs[key] for key, _, _ in rules.EPOCHS if key in epochs},
            "collections": {key: collections[key] for key in rules.COLLECTIONS
                            if collections.get(key, 0) >= (rules.COLLECTION_MINIMUM if minimum is None else minimum)},
            "departments": departments,
        }

    def narrowing(self, *, content=STRICT, sources=None, category=None, collection=None, epoch=None, department=None):
        """What these works can be narrowed by: ({epoch: count}, {museum: {department: count}}). Each list
        follows the other filter but not its own, so that another choice can be made in it."""
        with self.connection() as db:
            where, values = self._where(content, sources, category, None, collection, department)
            epochs = {row[0]: row[1] for row in db.execute(
                f"SELECT epoch, COUNT(*) FROM {BROWSED} WHERE {where} GROUP BY epoch", values)}
            where, values = self._where(content, sources, category, epoch, collection)
            departments = {}
            for row in db.execute(f"SELECT source, department, COUNT(*) FROM {BROWSED} WHERE {where} AND department!='' "
                                  "GROUP BY source, department ORDER BY source, COUNT(*) DESC, department", values):
                departments.setdefault(row[0], {})[row[1]] = row[2]
        return {key: epochs[key] for key, _, _ in rules.EPOCHS if key in epochs}, departments

    @staticmethod
    def _counted(db, by, where, values):
        """How many works that ``where`` lets through each museum, category, collection or epoch has: {key: count}."""
        if by in ("category", "collection"):
            sql = (f"SELECT filed.{by}, COUNT(*) FROM {BROWSED} CROSS JOIN work_{by} filed ON filed.work_id=w.id "
                   f"WHERE {where} GROUP BY 1")  # CROSS: SQLite reads the works first, half the time
        else:
            sql = f"SELECT {'source' if by == 'museum' else by}, COUNT(*) FROM {BROWSED} WHERE {where} GROUP BY 1"
        return {row[0]: row[1] for row in db.execute(sql, values)}

    def choices(self, *, sources, content=STRICT, museum=None, category=None, collection=None, epoch=None):
        """What the works of these four filters can be narrowed by: {filter: (count without it, {key: count})}. As in
        narrowing(), each list follows the other filters but not its own. A collection too small to be shown
        (COLLECTION_MINIMUM) is not offered, however many of its works are left here."""
        chosen = {"museum": museum, "category": category, "collection": collection, "epoch": epoch}
        order = {"museum": sources, "category": rules.CATEGORIES, "collection": rules.COLLECTIONS,
                 "epoch": [key for key, _, _ in rules.EPOCHS]}
        found = {}
        with self.connection() as db:
            for by in chosen:
                others = {**chosen, by: None}
                within = [others.pop("museum")] if others["museum"] else sources
                others.pop("museum", None)
                where, values = self._where(content, within, **others)
                counts = self._counted(db, by, where, values)
                total = db.execute(f"SELECT COUNT(*) FROM {BROWSED} WHERE {where}", values).fetchone()[0]
                if by == "collection":
                    held = self._counted(db, by, *self._where(content, sources))
                    counts = {key: count for key, count in counts.items() if held.get(key, 0) >= rules.COLLECTION_MINIMUM}
                found[by] = total, {key: counts[key] for key in order[by] if key in counts}
        return found

    def tiles(self, by, names, *, sources, content=STRICT, facets=None):
        """Those of ``names`` ({key: name}: museums, categories, collections or epochs, as ``by`` says) that have works, each
        with its count and a picture no other tile shows. ``facets``: those of the same works, when already read."""
        facets = facets or self.facets(content=content, sources=sources)
        counts = facets[{"museum": "sources", "category": "categories", "collection": "collections", "epoch": "epochs"}[by]]
        tiles, used = [], set()
        for key, name in names.items():
            if key not in counts:
                continue
            scope = {"sources": [key]} if by == "museum" else {"sources": sources, by: key}
            covers = self.covers(len(names) + 1, content=content, **scope)
            cover = next((work for work in covers if work["id"] not in used), covers[0] if covers else None)
            if cover:
                used.add(cover["id"])
                tiles.append({"key": key, "name": name, "count": counts[key], "cover": cover})
        return tiles

    def covers(self, limit, *, content=STRICT, sources=None, category=None, collection=None, epoch=None):
        """A few works that can stand for a museum, a category, a collection or an epoch: the best known first."""
        where, values = self._where(content, sources, category, epoch, collection)
        order, main = "highlight DESC, id", []
        if category in rules.CATEGORIES:  # a work that only shows some of it says little
            order, main = f"category IS NOT ?, {order}", [category]
        with self.connection() as db:
            return [self._work(row) for row in db.execute(
                f"SELECT * FROM work WHERE id IN (SELECT w.id FROM {BROWSED} WHERE {where} ORDER BY {order} LIMIT ?) "
                f"ORDER BY {order}", (*values, *main, limit, *main))]

    @staticmethod
    def _where(content, sources=None, category=None, epoch=None, collection=None, department=None, work_type=None,
               orientation=None, *, described=False):
        where, values = [_shown(content, "w.", described=described), "w.thumb_bytes IS NOT NULL"], []
        if sources is not None:
            # No museum: '' has no work. With "IN ()", SQLite could not use the index that BROWSED asks for.
            where.append(f"w.source IN ({','.join('?' * len(sources)) or repr('')})")
            values += sources
        if category == "other":
            where.append("w.category IS NULL")
        elif category:
            where.append("w.id IN (SELECT work_id FROM work_category WHERE category=?)")
            values.append(category)
        if collection:
            where.append("w.id IN (SELECT work_id FROM work_collection WHERE collection=?)")
            values.append(collection)
        for column, value in (("epoch", epoch), ("department", department), ("work_type", work_type)):
            if value:
                where.append(f"w.{column}=?")
                values.append(value)
        if orientation:
            where.append("w.width > w.height" if orientation == "landscape" else "w.height > w.width")
        return " AND ".join(where), values

    def get(self, source, source_id):
        with self.connection() as db:
            row = db.execute("SELECT * FROM work WHERE source=? AND source_id=?", (source, str(source_id))).fetchone()
        return self._work(row) if row else None

    @staticmethod
    def _work(row):
        return {**dict(row), "subjects": json.loads(row["subjects"])}

    def thumb_path(self, source, source_id):
        """Where a work's thumbnail is stored. Nothing else than a museum's key and a number makes a path."""
        source_id = str(source_id)
        if not re.fullmatch(r"[a-z]{1,20}", source) or not re.fullmatch(r"[0-9]{1,20}", source_id):
            raise ValueError("Invalid thumbnail path")
        return self.thumbs / source / source_id[-2:].zfill(2) / f"{source_id}.webp"

    # Filling

    def progress(self, source):
        with self.connection() as db:
            db.execute("INSERT OR IGNORE INTO progress(source) VALUES (?)", (source,))
            row = dict(db.execute("SELECT * FROM progress WHERE source=?", (source,)).fetchone())
        return {**row, "cursor": None if row["cursor"] is None else json.loads(row["cursor"])}

    def begin(self, source, *, complete, now):
        """Start a listing: of the whole collection, or of what changed since the last one started."""
        with self.connection() as db:
            db.execute(
                "UPDATE progress SET cursor='{}', complete=?, run=run+?, since=started_at, started_at=? WHERE source=?",
                (int(complete), int(complete), now, source))

    def save(self, source, step, *, now):
        """Write one step of a listing, whole or not at all. When it was the last of a complete listing, the works
        missing from this one and the one before are removed."""
        removed = []
        with self.connection() as db:
            progress = db.execute("SELECT * FROM progress WHERE source=?", (source,)).fetchone()
            for work in step.works:
                removed += self._put(db, work, progress["run"])
            mine = [(source, key) for key in step.seen]
            db.executemany(f"UPDATE work SET seen={int(progress['run'])} WHERE source=? AND source_id=?", mine)
            db.executemany("INSERT OR IGNORE INTO queue(source, source_id) VALUES (?,?)",
                           [(source, key) for key in step.queue])
            db.executemany("DELETE FROM queue WHERE source=? AND source_id=?", [(source, key) for key in step.read])
            db.executemany("UPDATE queue SET tries=tries+1 WHERE source=? AND source_id=?",
                           [(source, key) for key in step.unread])
            gone = list(step.gone)
            done = step.cursor is None
            if done and progress["complete"]:
                gone += self._missing(db, source, progress["run"])
            for key in gone:
                if db.execute("DELETE FROM work WHERE source=? AND source_id=?", (source, key)).rowcount:
                    removed.append((source, key))
            db.execute(
                "UPDATE progress SET cursor=?, errors=0, error='', retry_at=0, listed_at=?, complete_at=? WHERE source=?",
                (None if done else json.dumps(step.cursor), now if done else progress["listed_at"],
                 now if done and progress["complete"] else progress["complete_at"], source))
        for key in removed:  # after the commit: a file without a row is harmless, a row without its file is not
            self.thumb_path(*key).unlink(missing_ok=True)

    @staticmethod
    def _missing(db, source, run):
        known, seen = db.execute("SELECT COUNT(*), COALESCE(SUM(seen=?), 0) FROM work WHERE source=?", (run, source)).fetchone()
        if seen * 2 < known:
            log.warning("%s listed only %s of its %s known works: none is removed", source, seen, known)
            return []
        return [row[0] for row in db.execute("SELECT source_id FROM work WHERE source=? AND seen<?", (source, run - 1))]

    def _put(self, db, work, run):
        """Add or update one work. Returns it when its picture changed: the stored thumbnail is then stale."""
        work = {"begin_year": None, "end_year": None, "highlight": False, "department": "", "classification": "",
                **work}
        self.thumb_path(work["source"], work["source_id"])  # refuses an ID no thumbnail can be stored under
        row = {key: work.get(key) for key in ("source", "source_id", "width", "height", "begin_year", "end_year", "small")}
        row |= {key: work[key] if key in ("work_type", "era", "license") else str(work[key] or "") for key in TEXT}
        row |= {"highlight": int(bool(work["highlight"])), "subjects": json.dumps(work["subjects"]), "seen": run}
        # The same filters as the search: content.screen(), and the 4K criterion.
        found = flags(work)
        doubts = [reason for reason in screen(work, STRICT) if reason not in SENSITIVE]
        if "size" not in doubts and not covers_4k(work["width"], work["height"]):
            doubts.append("4k")
        row |= {"doubts": " ".join(doubts), **{key: int(key in found) for key in SENSITIVE}}
        filed = rules.categories(work)
        row |= {"category": filed[0] if filed else None, "epoch": rules.epoch(work["begin_year"], work["end_year"])}
        key = (row["source"], row["source_id"])
        old = db.execute("SELECT id, small FROM work WHERE source=? AND source_id=?", key).fetchone()
        stale = old is not None and old["small"] != row["small"]
        if old:
            db.execute(
                f"UPDATE work SET {','.join(f'{name}=:{name}' for name in COLUMNS)}"
                + (", thumb_bytes=NULL, thumb_tries=0, thumb_tried=0" if stale else "") + " WHERE id=:id",
                {**row, "id": old["id"]})
            work_id = old["id"]
        else:
            work_id = db.execute(
                f"INSERT INTO work({','.join(COLUMNS)}) VALUES ({','.join(':' + name for name in COLUMNS)})", row).lastrowid
        self._file(db, work_id, work, filed)
        return [key] if stale else []

    @staticmethod
    def _file(db, work_id, work, filed):
        db.execute("DELETE FROM work_category WHERE work_id=?", (work_id,))
        db.execute("DELETE FROM work_collection WHERE work_id=?", (work_id,))
        db.executemany("INSERT INTO work_category VALUES (?,?)", [(key, work_id) for key in filed])
        db.executemany("INSERT INTO work_collection VALUES (?,?)",
                       [(key, work_id) for key in rules.collections(work, filed)])

    def file_again(self, batch=500):
        """File the works again when the rules changed since they were. Returns whether it did something."""
        with self.connection() as db:
            state = {row[0]: int(row[1]) for row in db.execute("SELECT key, value FROM meta")}
            if state.get("rules") == rules.VERSION:
                return False
            # Where an interrupted run stopped, unless the rules changed again since.
            after = state.get("filed", 0) if state.get("filing") == rules.VERSION else 0
            rows = db.execute("SELECT * FROM work WHERE id>? ORDER BY id LIMIT ?", (after, batch)).fetchall()
            for row in rows:
                work = self._work(row)
                filed = rules.categories(work)
                db.execute("UPDATE work SET category=?, epoch=? WHERE id=?",
                           (filed[0] if filed else None, rules.epoch(row["begin_year"], row["end_year"]), row["id"]))
                self._file(db, row["id"], work, filed)
            done = {"rules": rules.VERSION} if len(rows) < batch else {"filing": rules.VERSION, "filed": rows[-1]["id"]}
            db.executemany("INSERT OR REPLACE INTO meta VALUES (?,?)", [(key, str(value)) for key, value in done.items()])
        return bool(rows)

    def fail(self, source, error, retry_at):
        """Remember that a museum did not answer, and when to ask it again. Its place in the listing is kept."""
        with self.connection() as db:
            db.execute("UPDATE progress SET errors=errors+1, error=?, retry_at=? WHERE source=?",
                       (str(error)[:300], retry_at, source))

    def retry_now(self):
        """End every museum's pause. How often each failed stays counted."""
        with self.connection() as db:
            db.execute("UPDATE progress SET retry_at=0")

    def known(self, source, keys):
        """Those of these works the catalogue has: {source_id: work}."""
        keys, found = list(keys), {}
        with self.connection() as db:
            for start in range(0, len(keys), 500):
                part = keys[start:start + 500]
                for row in db.execute(f"SELECT * FROM work WHERE source=? AND source_id IN ({','.join('?' * len(part))})",
                                      (source, *part)):
                    found[row["source_id"]] = self._work(row)
        return found

    def ids(self, source):
        with self.connection() as db:
            return {row[0] for row in db.execute("SELECT source_id FROM work WHERE source=?", (source,))}

    def queued(self, source, limit):
        """The next objects to read, those that never failed first: [(source_id, how often it failed)]."""
        with self.connection() as db:
            return [tuple(row) for row in db.execute(
                "SELECT source_id, tries FROM queue WHERE source=? ORDER BY tries, source_id LIMIT ?", (source, limit))]

    # Thumbnails

    def missing_thumbs(self, source, limit, *, content, now):
        """Works that may be shown and have no thumbnail yet: the best known first, then the wide ones."""
        with self.connection() as db:
            return [self._work(row) for row in db.execute(
                f"""SELECT * FROM work WHERE source=? AND thumb_bytes IS NULL AND {_shown(content)}
                    AND (thumb_tries=0 OR thumb_tries<? AND thumb_tried<? OR thumb_tried<?)
                    ORDER BY thumb_tries, highlight DESC, width>height DESC, id LIMIT ?""",
                (source, TRIES, now - TRY_AGAIN, now - TRY_LATER, limit))]

    def put_thumb(self, work, data):
        path = self.thumb_path(work["source"], work["source_id"])
        if data is not None:
            private_write(path, data)
        size = path.stat().st_size
        with self.connection() as db:
            db.execute("UPDATE work SET thumb_bytes=?, thumb_tries=0 WHERE id=?", (size, work["id"]))

    def miss_thumb(self, work, now):
        with self.connection() as db:
            db.execute("UPDATE work SET thumb_tries=thumb_tries+1, thumb_tried=? WHERE id=?", (now, work["id"]))

    def size(self):
        """The bytes the catalogue takes on disk, its thumbnails counted in whole blocks."""
        with self.connection() as db:
            stored = db.execute("SELECT COALESCE(SUM((thumb_bytes + ?) / ? * ?), 0) FROM work WHERE thumb_bytes IS NOT NULL",
                                (BLOCK - 1, BLOCK, BLOCK)).fetchone()[0]
        return stored + sum(path.stat().st_size for path in self.root.glob("*") if path.is_file())
