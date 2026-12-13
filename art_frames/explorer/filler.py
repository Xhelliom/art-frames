"""The night task that fills the local catalogue, then keeps it fresh.

One thread, apart from the TVs' command queues (jobs.py): their record is lost at each restart, while this work
takes several nights. It wakes each minute and, between NIGHT's hours, makes one short round after another: one step
of each museum's listing, then a few thumbnails of each, so that every museum grows from the first night. All it
knows is in the catalogue, so it can stop anywhere.

By day, someone can ask for one "series" (fill_now): the same rounds, at once, until each museum has SERIES more
thumbnails or has nothing left to do. It is not stored: a restart drops it, and the night goes on.

A museum that does not answer is left alone for a while, longer each time; the others go on. The folder never takes
more than CAP, and nothing is written when the disk has less than RESERVE left: settings and artwork share it.
"""

from __future__ import annotations

import http.client
import io
import logging
import shutil
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from zoneinfo import ZoneInfo

from PIL import Image, ImageOps

from ..network import fetch
from .listings import LISTINGS, REFUSALS, Task

NIGHT = range(1, 6)  # hours, in the household's timezone
TICK = 60  # seconds between two looks when there is nothing to do
CAP, RESERVE = 2_000_000_000, 1_000_000_000
LIST_SPACE = 500_000_000  # for the largest list a museum publishes
THUMB_SIDE, THUMB_QUALITY = 400, 75
THUMB_BYTES = 1_000_000  # a "small" picture heavier than this is left out
THUMBS = 3  # for each download a museum allows at once, in a round
SERIES = 200  # works of each museum that "Fill now" adds
PATIENCE = 4  # refusals in a row
FIRST_PAUSE, REFUSED_PAUSE, LONGEST_PAUSE = 60, 300, 6 * 3600

log = logging.getLogger(__name__)


class Stopped(Exception):
    """The app is closing, or the night is over with no series asked: the step under way is dropped and will be made again."""


def thumbnail(data):
    """The stored form of a museum's small picture: WebP, 400 px on its long side."""
    with Image.open(io.BytesIO(data)) as raw:
        if raw.format not in {"JPEG", "PNG", "WEBP"}:
            raise ValueError("Unknown picture format")
        picture = ImageOps.exif_transpose(raw).convert("RGB")
    picture.thumbnail((THUMB_SIDE, THUMB_SIDE), Image.Resampling.LANCZOS)
    output = io.BytesIO()
    picture.save(output, "WEBP", quality=THUMB_QUALITY)
    return output.getvalue()


class Filler:
    """``settings()`` gives (the enabled museums, the household's content filter, its timezone's name)."""

    def __init__(self, catalogue, settings, *, listings=LISTINGS, fetch=fetch, clock=time.time, delay=TICK,
                 free=lambda folder: shutil.disk_usage(folder).free):
        self.catalogue, self.settings, self.listings = catalogue, settings, listings
        self.fetch, self.clock, self.delay, self.free = fetch, clock, delay, free
        self.stopping = threading.Event()
        self.wake = threading.Event()  # a series was asked, or the app is closing
        self.series = None  # of the series under way: {museum: thumbnails it stored}
        self.asking = threading.Lock()
        self.thread = None
        self.full = False  # already said in the log
        self.paused = {}  # {museum: (failures in a row, when to ask its image server again)}

    def night(self):
        try:
            zone = ZoneInfo(self.settings()[2])
        except (KeyError, ValueError, OSError):
            zone = None
        return datetime.fromtimestamp(self.clock(), zone).hour in NIGHT

    def _may_work(self):
        return self.series is not None or self.night()

    def _wait(self, seconds):
        if self.stopping.wait(seconds) or not self._may_work():
            raise Stopped

    # A series

    def fill_now(self):
        """Ask for a series. False at night, when the filling runs already, or when a series does."""
        with self.asking:
            if self.series is not None or self.night():
                return False
            self.series = dict.fromkeys((source for source in self.settings()[0] if source in self.listings), 0)
        self.wake.set()
        return True

    def _served(self, source):
        """Whether the series has nothing more to ask this museum. Never at night."""
        series = self.series
        return series is not None and not self.night() and series.get(source, SERIES) >= SERIES

    # One round

    def round(self):
        """One step of each museum. Returns whether there may be more to do at once."""
        enabled, content, _zone = self.settings()
        worked = self.catalogue.file_again()
        for source in enabled:
            listing = self.listings.get(source)
            if listing is None or self._served(source):
                continue
            if self.stopping.is_set() or not self._may_work():
                return False
            room = self._room()
            if room is None:
                return False
            # A museum's lists and its pictures come from different servers: one may fail without the other.
            stored = room and self._try(source, self._thumbs, listing, content)
            listed = (listing.ready() or not stored) and self._try(source, self._list, listing)
            if stored is None or listed is None:
                return False
            worked |= stored or listed
        return worked

    def _try(self, source, work, *args):
        """Whether this part of a round did something; None when the filler must stop."""
        try:
            return work(*args)
        except Stopped:
            return None
        except (OSError, ValueError, http.client.HTTPException) as error:  # FetchError is a ValueError
            self._pause(source, work, error)
        except Exception as error:  # one museum's surprise must not stop the others
            log.exception("Explorer: %s could not be read", source)
            self._pause(source, work, error)
        return False

    def _room(self):
        """Whether thumbnails may be added; None when nothing may be written at all."""
        self.catalogue.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        low = self.free(self.catalogue.root) < RESERVE
        over = low or self.catalogue.size() >= CAP
        if over and not self.full:
            log.warning("Explorer stops filling: %s", "the disk is nearly full" if low else "its folder is full")
        self.full = over
        return None if low else not over

    def _pause(self, source, work, error):
        now, pictures = self.clock(), work == self._thumbs
        errors = self.paused.get(source, (0, 0))[0] if pictures else self.catalogue.progress(source)["errors"]
        first = REFUSED_PAUSE if getattr(error, "status", None) in REFUSALS else FIRST_PAUSE
        pause = min(first * 2 ** min(errors, 10), LONGEST_PAUSE)
        if pictures:
            self.paused[source] = errors + 1, now + pause
        else:
            self.catalogue.fail(source, f"{type(error).__name__}: {error}", now + pause)
        log.warning("Explorer: %s (%s) did not answer (%s), next try in %s min", source,
                    "pictures" if pictures else "list", getattr(error, "status", None) or type(error).__name__, pause // 60)

    def _list(self, listing):
        source, now = listing.KEY, self.clock()
        progress = self.catalogue.progress(source)
        if progress["retry_at"] > now:
            return False
        if progress["cursor"] is None:
            kind = listing.due(progress, now)
            if kind is None:
                return False
            if kind == "complete" and self.free(self.catalogue.root) < RESERVE + LIST_SPACE:
                raise OSError("Not enough room for the museum's list")
            self.catalogue.begin(source, complete=kind == "complete", now=now)
            progress = self.catalogue.progress(source)
            log.info("Explorer: listing %s (%s)", source, kind)
        step = listing.step(Task(self.catalogue, progress["cursor"], bool(progress["complete"]), progress["since"],
                                 progress["errors"], self.catalogue.root, self._wait))
        self.catalogue.save(source, step, now=self.clock())
        if step.cursor is None:
            log.info("Explorer: %s is listed", source)
        return True

    def _thumbs(self, listing, content):
        if self.paused.get(listing.KEY, (0, 0))[1] > self.clock():
            return False
        limit = THUMBS * listing.WORKERS
        if self.series is not None and not self.night():
            limit = min(limit, SERIES - self.series.get(listing.KEY, SERIES))
        works = self.catalogue.missing_thumbs(listing.KEY, limit, content=content, now=self.clock())
        if not works:
            return False

        refusals = []

        def read(work):
            if refusals:  # the rest of the batch is not even asked
                return Stopped()
            if self.catalogue.thumb_path(work["source"], work["source_id"]).is_file():
                return None  # of an earlier catalogue, or of a stop between the file and its row
            try:
                return thumbnail(self.fetch(work["small"], hosts=listing.HOSTS, limit=THUMB_BYTES))
            except (OSError, ValueError, SyntaxError, http.client.HTTPException, Image.DecompressionBombError) as error:
                if getattr(error, "status", None) in REFUSALS:
                    refusals.append(error)
                return error

        with ThreadPoolExecutor(max_workers=listing.WORKERS) as pool:
            results = list(pool.map(read, works))
        # A refusal is about us, not about this picture. But one picture refused for ever, while others of its batch
        # arrive or after several pauses, must not hold back the rest.
        its_own = any(not isinstance(result, Exception) for result in results) \
            or self.paused.get(listing.KEY, (0, 0))[0] >= PATIENCE
        for work, result in zip(works, results, strict=True):
            if not isinstance(result, Exception):
                self.catalogue.put_thumb(work, result)
                if self.series is not None and listing.KEY in self.series:
                    self.series[listing.KEY] += 1
            elif not isinstance(result, Stopped) and (its_own or result not in refusals):
                self.catalogue.miss_thumb(work, self.clock())
        if refusals:
            raise refusals[0]
        if all(isinstance(result, (OSError, http.client.HTTPException)) for result in results):
            raise results[0]  # the museum, or our own network, is down
        self.paused.pop(listing.KEY, None)
        return True

    # Its thread

    def tick(self):
        """One look at what there is to do. Returns how long to wait before the next."""
        try:
            worked = self._may_work() and self.round()
        except Exception as error:  # a locked or full disk: look again in a minute
            log.warning("The Explorer catalogue was not filled (%s)", type(error).__name__)
            return TICK
        if self.series is not None and (not worked or all(count >= SERIES for count in self.series.values())):
            log.info("Explorer: the series is over (%s)", self.series)
            self.series = None
        return 0.1 if worked else TICK

    def _loop(self):
        wait = self.delay
        while True:
            self.wake.wait(wait)
            self.wake.clear()
            if self.stopping.is_set():
                return
            wait = self.tick()

    def start(self):
        self.thread = threading.Thread(target=self._loop, name="art-frames-explorer", daemon=True)
        self.thread.start()

    def stop(self):
        self.stopping.set()
        self.wake.set()
