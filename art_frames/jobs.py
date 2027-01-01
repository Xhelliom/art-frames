"""Per-TV command queue and an in-memory activity record for the web UI.

Each TV gets one worker thread that runs its queued commands in order. A command
waits for a running scheduler pass instead of failing as busy. A bulk import has its
own queue (a "lane"), so it never holds back a TV command. Nothing here is saved:
a restart drops the queue and the record.
"""

from __future__ import annotations

import logging
import secrets
import threading
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime
from time import monotonic

from flask_babel import LazyString, lazy_gettext, ngettext
from flask_babel import gettext as _

from .controller import CALLER

log = logging.getLogger(__name__)
# A queued command waits this long for a scheduler pass, then fails.
JOB_WAIT = 10 * 60
QUEUE_LIMIT, HISTORY = 10, 100
# The controller's stage, in plain words.
STEPS = {
    "status": lazy_gettext("Reading the TV status"),
    "wake": lazy_gettext("Waking the TV"),
    "render": lazy_gettext("Making the picture"),
    "publish": lazy_gettext("Sending the image to the TV"),
}
WAITING = lazy_gettext("Waiting for another TV update to finish")
# Result data a job may add to its entry. A run can also say "skipped": nothing happened (asleep, busy).
EXTRA = ("pending", "revision")
BUSY_TEXT = lazy_gettext("Another TV update ran for too long. Try again.")
IMPORTS = "import"  # the lane of the bulk imports
# A new playlist's first works: how many, and how many misses in a row end one search's share.
FIRST_WORKS, FIRST_MISSES = 5, 3


class QueueFull(ValueError):
    """This TV already has QUEUE_LIMIT commands waiting."""


def _now():
    return datetime.now().astimezone()


@dataclass(eq=False)
class Job:
    tv: str
    tv_name: str
    label: str
    key: tuple
    source: str = "you"
    run: object = None
    controller: object = None
    step_text: str = lazy_gettext("Talking to the TV")
    staged: bool = False  # the controller's _stage describes the step
    place: str = "notice"  # where the result shows: a page notice or the Art Mode panel
    id: str = field(default_factory=lambda: secrets.token_urlsafe(9))
    state: str = "queued"
    locked: bool = False
    queued_at: datetime = field(default_factory=_now)
    started_at: datetime | None = None
    finished_at: datetime | None = None
    message: str = ""
    category: str = ""
    extra: dict = field(default_factory=dict)
    started: float = 0.0
    duration: float | None = None
    lane: str = ""  # a queue apart from the TV's own, for work that never talks to the TV
    progress: dict | None = None  # of a bulk import: {"done", "total", "failed"}

    @property
    def queue(self):
        return self.lane or self.tv

    @property
    def finished(self):
        return self.state in {"done", "skipped", "failed", "cancelled"}

    def step(self):
        if self.state != "running":
            return ""
        if self.progress:
            return _("%(done)s of %(total)s works processed", done=self.progress["done"], total=self.progress["total"])
        if not self.locked:
            return WAITING
        if self.staged:
            return STEPS.get(getattr(self.controller, "_stage", ""), self.step_text)
        return self.step_text

    def public(self):
        """Only fixed labels, the TV's own name, times and result text; never addresses or tokens.

        A label or a result can be a lazy text (flask_babel): str() puts it in the language of the page
        that reads the record. Pages get these plain strings, which templates escape.
        """
        stamp = lambda value: value.isoformat(timespec="seconds") if value else None  # noqa: E731
        return {
            "id": self.id, "tv": self.tv, "tv_name": self.tv_name, "label": str(self.label), "source": self.source,
            "state": self.state, "step": str(self.step()), "queued_at": stamp(self.queued_at),
            "started_at": stamp(self.started_at), "finished_at": stamp(self.finished_at),
            "duration": self.duration, "message": str(self.message), "category": self.category,
            "place": self.place, **({"progress": dict(self.progress)} if self.progress else {}),
            **{key: self.extra[key] for key in EXTRA if key in self.extra},
        }


def _added(count):
    return ngettext("%(num)s work added to your artwork.", "%(num)s works added to your artwork.", count)


def _not_added(count):
    return ngettext("%(num)s work could not be added.", "%(num)s works could not be added.", count)


def _import_result(added, failed, collection):
    return " ".join([*([_added(added)] if added else []),
                     *([_("Collection: %(name)s.", name=collection)] if added and collection else []),
                     *([_not_added(failed)] if failed else [])])


def import_job(tv, tv_name, works, import_one, *, into=(), collection=""):
    """A bulk import: ``import_one(*work)`` for each of the ``works``, one at a time, counting as it goes.
    A work that fails is counted and never stops the others. ``tv`` is the TV whose page asked, ``into``
    the IDs of the playlist and the collection the works go to, if any, and ``collection`` that collection's name."""
    works = tuple(works)
    progress = {"done": 0, "total": len(works), "failed": 0}

    def run():
        for work in works:
            try:
                import_one(*work)
            except Exception as error:  # whatever one museum or picture does, the others are still imported
                log.warning("A work from %s could not be imported: %s: %s", work[0], type(error).__name__, error, exc_info=True)
                progress["failed"] += 1
                progress.setdefault("missed", []).append(":".join(work))  # the page keeps them to be added
            progress["done"] += 1
        failed = progress["failed"]
        category = "success" if not failed else "error" if failed == len(works) else "info"
        return LazyString(_import_result, len(works) - failed, failed, collection), category

    label = LazyString(lambda: ngettext("Add %(num)s work", "Add %(num)s works", len(works)))
    key = (IMPORTS, *into, *works)
    return Job(tv, tv_name, label, key, run=run, lane=f"{IMPORTS}:{tv}", progress=progress, place="artwork")


def _first_result(added):
    if added:
        return _added(added)
    return _("No work was found for it: the museums did not answer, or had nothing that fits.")


def first_works_job(tv, tv_name, playlist_id, searches, add_one):
    """The first works of a new playlist, FIRST_WORKS in all, its ``searches`` taking turns.
    ``add_one(search)`` adds one work and says whether it did."""
    def run():
        misses = dict.fromkeys(searches, 0)
        added = 0
        while misses and added < FIRST_WORKS:
            for search in list(misses):
                if added == FIRST_WORKS:
                    break
                if add_one(search):
                    added, misses[search] = added + 1, 0
                    continue
                misses[search] += 1
                if misses[search] == FIRST_MISSES:
                    del misses[search]
        return LazyString(_first_result, added), "success" if added else "info"

    # A lane of its own: neither a TV command nor a long bulk import keeps the new playlist waiting.
    return Job(tv, tv_name, lazy_gettext("Looking for the first works…"), ("first-works", playlist_id), run=run,
               lane=f"first-works:{tv}", place="artwork")


class Jobs:
    """mode "thread" runs each TV's queue on a daemon thread; "inline" runs a job as it is added;
    "manual" waits for drain(). Tests use the last two."""

    def __init__(self, *, mode="thread"):
        self.mode = mode
        self.cond = threading.Condition()
        self.queues, self.running, self.workers = {}, {}, {}
        self.passes = {}  # scheduler passes that hold a TV now
        self.history = deque(maxlen=HISTORY)
        self.describe = None  # web.py sets this: (kind, result, controller, failed) -> (text, category[, extra]) | None

    def submit(self, job):
        """Queue a job and return (job, added).

        A repeat of the last queued command is returned as is, but takes the new job's place, so
        its result shows where the latest click was. A command that differs from it is added even
        when an earlier entry matches, so on, off, on still ends on. A running job is never
        reused: it may have read the TV or the preview before this click.
        """
        with self.cond:
            queue = self.queues.setdefault(job.queue, deque())
            if queue and queue[-1].key == job.key:
                queue[-1].place = job.place
                return queue[-1], False
            if len(queue) >= QUEUE_LIMIT and job.lane:
                raise QueueFull(_("Too many imports are waiting. Wait for one to finish, then try again."))
            if len(queue) >= QUEUE_LIMIT:
                raise QueueFull(_("This TV already has %(count)s commands waiting. Wait for one to finish, then try again.",
                                  count=QUEUE_LIMIT))
            queue.append(job)
            self.cond.notify_all()
            if self.mode == "thread" and job.queue not in self.workers:
                worker = threading.Thread(target=self._work, args=(job.queue,), name=f"art-frames-jobs-{job.queue[:8]}",
                                          daemon=True)
                self.workers[job.queue] = worker
                worker.start()
        if self.mode == "inline":
            self.drain(job.queue)
        return job, True

    def cancel(self, job_id):
        """Cancel a queued job. Returns False for a job that started, finished or is unknown."""
        with self.cond:
            for queue in self.queues.values():
                for job in queue:
                    if job.id == job_id:
                        queue.remove(job)
                        job.state, job.finished_at, job.category = "cancelled", _now(), "info"
                        job.message = lazy_gettext("Cancelled before it started.")
                        self.history.appendleft(job)
                        self.cond.notify_all()
                        return True
        return False

    def get(self, job_id):
        with self.cond:
            for job in [*self.running.values(), *self.passes.values(), *self.history]:
                if job.id == job_id:
                    return job
            for queue in self.queues.values():
                for job in queue:
                    if job.id == job_id:
                        return job
        return None

    def wait(self, job_id, timeout):
        """Block until a job finishes (for tests); returns whether it did."""
        with self.cond:
            return self.cond.wait_for(lambda: (job := self.get(job_id)) is not None and job.finished, timeout)

    def active(self):
        with self.cond:
            return len(self.running) + sum(len(queue) for queue in self.queues.values())  # your commands only

    def snapshot(self):
        with self.cond:
            running = sorted([*self.running.values(), *self.passes.values()], key=lambda job: job.started)
            queued = sorted((job for queue in self.queues.values() for job in queue), key=lambda job: job.queued_at)
            return {
                "running": [job.public() for job in running],
                "queued": [job.public() for job in queued],
                "recent": [job.public() for job in self.history],
            }

    def drain(self, tv=None):
        """Run queued jobs in this thread until the queue (one TV's or lane's, or every one) is empty."""
        while True:
            with self.cond:
                tvs = [tv] if tv else list(self.queues)
                ready = next((item for item in tvs if self.queues.get(item) and item not in self.running), None)
                if ready is None:
                    return
                job = self._take(ready)
            self._run(job)

    def _take(self, tv):
        job = self.queues[tv].popleft()
        job.state, job.started_at, job.started = "running", _now(), monotonic()
        self.running[tv] = job  # tv: the queue's name
        return job

    def _work(self, tv):
        while True:
            with self.cond:
                if not self.queues.get(tv):
                    del self.workers[tv]  # a later submit starts a new worker
                    return
                job = self._take(tv)
            self._run(job)

    def _run(self, job):
        def locked():
            job.locked = True
        CALLER.wait, CALLER.locked, CALLER.timed_out = JOB_WAIT, locked, False
        try:
            text, category, *extra = job.run()
        except Exception as error:
            log.warning("TV %s: queued command failed: %s", job.tv, type(error).__name__)
            text, category, extra = lazy_gettext("That command could not be completed. Try again."), "error", []
        finally:
            timed_out = vars(CALLER).pop("timed_out", False)
            vars(CALLER).pop("wait", None), vars(CALLER).pop("locked", None)
        if timed_out:
            text, category = BUSY_TEXT, "error"
        extra = dict(extra[0]) if extra else {}
        skipped = extra.pop("skipped", False)
        with self.cond:
            job.message, job.category, job.extra = text, category, extra
            self._finish(job, "failed" if category == "error" else "skipped" if skipped else "done")
            self.running.pop(job.queue, None)
            self.cond.notify_all()

    def _finish(self, job, state):
        job.state, job.finished_at = state, _now()
        job.duration = round(monotonic() - job.started, 1) if job.started else None
        job.run = job.controller = None  # keep no TV objects in the record
        self.history.appendleft(job)

    def scheduled(self, tv, tv_name, controller, kind, label, fn):
        """Run one scheduler pass. It shows as running once it holds the TV, and stays in the
        record only when it did something notable."""
        entry = Job(tv, tv_name, label, ("schedule", kind), source="schedule", controller=controller, staged=True,
                    state="running")

        def locked():
            with self.cond:
                entry.locked, entry.started_at, entry.started = True, _now(), monotonic()
                self.passes[entry.id] = entry
        before = getattr(controller, "_reported", None)
        CALLER.locked = locked
        try:
            result = fn()
        finally:
            vars(CALLER).pop("locked", None)
            with self.cond:
                self.passes.pop(entry.id, None)
        reported = getattr(controller, "_reported", None)
        failed = result == "failed" and reported is not None and reported != before
        try:
            note = self.describe(kind, result, controller, failed) if self.describe and entry.locked else None
        except Exception as error:  # one TV's record must never stop another TV's pass
            log.warning("TV %s: scheduler pass could not be recorded: %s", tv, type(error).__name__)
            note = None
        if note:
            with self.cond:
                entry.message, entry.category, *extra = note
                skipped = bool(extra and extra[0].get("skipped"))
                self._finish(entry, "failed" if note[1] == "error" else "skipped" if skipped else "done")
                self.cond.notify_all()
        return result
