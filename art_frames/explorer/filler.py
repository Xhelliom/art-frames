"""The night task that fills the local catalogue, then keeps it fresh.

One thread, apart from the TVs' command queues (jobs.py): their record is lost at each restart, while this work
takes several nights. It wakes each minute and, between NIGHT's hours, makes one short round after another: one step
of each museum's listing, then a few thumbnails of each, so that every museum grows from the first night. All it
knows is in the catalogue, so it can stop anywhere.

By day, someone can ask for one "series" (fill_now): the same rounds, at once, until each museum has SERIES new
thumbnails or has nothing left to do, which the series then says. It is not stored: a restart drops it, and the
night goes on.

A museum that does not answer is left alone for a while, longer each time; the others go on. When it is the
network that failed (no name, no answer in time), it is asked again within minutes, and a series waits for that.
"Fill now" ends every pause. The folder never takes
more than CAP, and nothing is written when the disk has less than RESERVE left: settings and artwork share it.
"""

from __future__ import annotations

import errno
import http.client
import io
import logging
import shutil
import socket
import sqlite3
import ssl
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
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
NETWORK_PAUSE, QUICK_TRIES = 120, 4  # after a network failure: 2, 4, 8, 16 min, then longer and longer
UNREACHABLE = (errno.ENETDOWN, errno.ENETUNREACH, errno.EHOSTDOWN, errno.EHOSTUNREACH)

log = logging.getLogger(__name__)


class Stopped(Exception):
    """The app is closing, or the night is over with no series asked: the step under way is dropped and will be made again."""


def passing(error):
    """Whether this failure is of the network, that may be back in a moment."""
    return isinstance(error, (socket.gaierror, TimeoutError, ConnectionError, ssl.SSLError, http.client.HTTPException)) \
        or isinstance(error, OSError) and error.errno in UNREACHABLE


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
        # What did not answer last: {(museum, of its pictures): (network failures in a row, when to ask again,
        # whether it refused us)}
        self.failures = {}
        # Of the last series: {"added": thumbnails, "failed": museums that did not answer, "empty": those with
        # nothing more to add}
        self.report = None

    def _zone(self):
        try:
            return ZoneInfo(self.settings()[2])
        except (KeyError, ValueError, OSError):
            return None

    def night(self):
        return datetime.fromtimestamp(self.clock(), self._zone()).hour in NIGHT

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
            # Someone asks for a try: no museum waits any longer. The polite spacing of the calls stays.
            try:
                self.catalogue.retry_now()
            except (OSError, sqlite3.Error) as error:
                log.warning("Explorer: the pauses could not be ended (%s)", type(error).__name__)
            self.paused.clear()
            self.failures.clear()
            self.report = None
            self.series = dict.fromkeys((source for source in self.settings()[0] if source in self.listings), 0)
        self.wake.set()
        return True

    def _served(self, source):
        """Whether the series has nothing more to ask this museum. Never at night."""
        series = self.series
        return series is not None and not self.night() and series.get(source, SERIES) >= SERIES

    def states(self, sources):
        """How each museum is doing: {museum: ("ok", None), ("waiting", when it is next asked) or ("down", None)}."""
        now, series, found = self.clock(), self.series, {}
        for source in sources:
            times, state = [], "ok"
            for (name, _pictures), (blips, retry_at, refused) in list(self.failures.items()):
                if name != source:
                    continue
                if refused or 0 < blips <= QUICK_TRIES:
                    times.append(retry_at)
                else:
                    state = "down"
            if not times and state == "ok":  # a pause written before a restart
                retry_at = self.catalogue.progress(source)["retry_at"]
                times = [retry_at] if retry_at > now else []
            if times and state == "ok":
                held = series is not None and source in series  # else nothing asks it before the night
                found[source] = "waiting", min(times) if held else self._at_night(max(min(times), now))
            else:
                found[source] = state, None
        return found

    def _at_night(self, moment):
        """The first time from ``moment`` on that is in the night."""
        when = datetime.fromtimestamp(moment, self._zone())
        if when.hour in NIGHT:
            return moment
        if when.hour >= NIGHT.stop:
            when += timedelta(days=1)
        return when.replace(hour=NIGHT.start, minute=0, second=0, microsecond=0).timestamp()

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
        refused = getattr(error, "status", None) in REFUSALS
        blips = self.failures.get((source, pictures), (0,))[0] + 1 if passing(error) else 0
        if blips:  # not counted with the other failures: those of earlier days must not make this one wait
            pause = min(NETWORK_PAUSE * 2 ** min(blips - 1, 10), LONGEST_PAUSE)
        else:
            pause = min((REFUSED_PAUSE if refused else FIRST_PAUSE) * 2 ** min(errors, 10), LONGEST_PAUSE)
        self.failures[source, pictures] = blips, now + pause, refused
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
                self.failures.pop((source, False), None)
                return False
            if kind == "complete" and self.free(self.catalogue.root) < RESERVE + LIST_SPACE:
                raise OSError("Not enough room for the museum's list")
            self.catalogue.begin(source, complete=kind == "complete", now=now)
            progress = self.catalogue.progress(source)
            log.info("Explorer: listing %s (%s)", source, kind)
        step = listing.step(Task(self.catalogue, progress["cursor"], bool(progress["complete"]), progress["since"],
                                 progress["errors"], self.catalogue.root, self._wait))
        self.catalogue.save(source, step, now=self.clock())
        self.failures.pop((source, False), None)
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
            self.failures.pop((listing.KEY, True), None)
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
        # A network cut says nothing of these pictures either: they keep their tries for when it is back.
        cut = all(passing(result) for result in results)
        for work, result in zip(works, results, strict=True):
            if not isinstance(result, Exception):
                self.catalogue.put_thumb(work, result)
                # A file that was already there shows again, but the series did not bring it.
                if result is not None and self.series is not None and listing.KEY in self.series:
                    self.series[listing.KEY] += 1
            elif not isinstance(result, Stopped) and (its_own or result not in refusals and not cut):
                self.catalogue.miss_thumb(work, self.clock())
        if refusals:
            raise refusals[0]
        if all(isinstance(result, (OSError, http.client.HTTPException)) for result in results):
            raise results[0]  # the museum, or our own network, is down
        self.paused.pop(listing.KEY, None)
        self.failures.pop((listing.KEY, True), None)
        return True

    # Its thread

    def tick(self):
        """One look at what there is to do. Returns how long to wait before the next."""
        now = self.clock()
        try:
            worked = self._may_work() and self.round()
        except Exception as error:  # a locked or full disk: look again in a minute
            log.warning("The Explorer catalogue was not filled (%s)", type(error).__name__)
            return TICK
        series = self.series
        if series is not None and (not worked and not self._retrying(now)
                                   or all(count >= SERIES for count in series.values())):
            self._end(series)
        return 0.1 if worked else TICK

    def _retrying(self, now):
        """Whether the series waits for a museum the network cut off a moment ago."""
        return any(0 < blips <= QUICK_TRIES and retry_at > now and self.series.get(source, SERIES) < SERIES
                   for (source, _pictures), (blips, retry_at, _refused) in self.failures.items())

    def _end(self, series):
        failed = [source for source, count in series.items()
                  if count < SERIES and any(name == source for name, _pictures in self.failures)]
        # Short of its goal and it did answer: it had no more, unless nothing could be written.
        empty = [] if self.full else [source for source, count in series.items()
                                      if count < SERIES and source not in failed]
        if empty:
            log.info("Explorer: nothing more to add: %s", ", ".join(empty))
        self.report = {"added": sum(series.values()), "failed": failed, "empty": empty}
        if failed:
            log.warning("Explorer: the series is over but did not answer: %s (%s)", ", ".join(failed), series)
        else:
            log.info("Explorer: the series is over (%s)", series)
        self.series = None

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
