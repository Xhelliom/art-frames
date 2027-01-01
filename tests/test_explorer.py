"""Explorer's local catalogue: how it is filled at night, taken up again after a stop, and browsed. No network."""

import csv
import errno
import io
import json
import socket
import sqlite3
import threading
from contextlib import closing
from datetime import datetime
from pathlib import Path

import pytest
from PIL import Image

from art_frames import network
from art_frames.explorer import Catalogue, Filler, filler, listings, rules
from art_frames.explorer.listings import Step, Task
from art_frames.network import FetchError
from art_frames.providers import STRICT, ContentFilter, commons, met
from art_frames.web import create_app

NIGHT = datetime(2026, 12, 12, 2, 0).timestamp()
NOON = datetime(2026, 12, 12, 12, 0).timestamp()


def work(number, **changes):
    return {
        "source": "nga", "source_id": str(number), "title": f"River {number}", "artist": "Someone", "year": "1850",
        "begin_year": 1850, "end_year": 1850, "work_type": "painting", "era": None, "license": "CC0",
        "rights": "Public domain", "source_url": "https://example.org/1", "image": "https://example.org/i.jpg",
        "thumb": "https://example.org/t.jpg", "small": f"https://example.org/{number}.jpg", "width": 6000,
        "height": 4000, "subjects": ["landscape"], "department": "French", "classification": "Painting",
        "highlight": False, **changes,
    }


def jpeg(size=(800, 600), format="JPEG"):
    stream = io.BytesIO()
    Image.new("RGB", size, "teal").save(stream, format)
    return stream.getvalue()


class Museum(listings.Listing):
    """A museum of ``pages``, one page a step."""

    HOSTS, WORKERS = {"example.org"}, 2

    def __init__(self, key, pages):
        super().__init__()
        self.KEY, self.pages, self.asked_pages, self.error = key, pages, [], None

    def due(self, progress, now):
        return None if progress["complete_at"] else "complete"

    def step(self, task):
        page = task.cursor.get("page", 0)
        self.asked_pages.append(page)
        if self.error:
            raise self.error
        works = [{**item, "source": self.KEY} for item in self.pages[page]]
        return Step({"page": page + 1} if page + 1 < len(self.pages) else None, works)


@pytest.fixture
def catalogue(tmp_path):
    return Catalogue(tmp_path / "explorer")


def fill(catalogue, *museums, now=NIGHT, content=STRICT, fetch=lambda url, **_: jpeg(), free=10**12, **options):
    clock = now if callable(now) else lambda: now
    local = datetime.now().astimezone().tzinfo
    made = Filler(catalogue, lambda: ([m.KEY for m in museums], content, str(local)),
                  listings={m.KEY: m for m in museums}, fetch=fetch, clock=clock, free=lambda folder: free, **options)
    made.night = lambda: datetime.fromtimestamp(clock()).hour in filler.NIGHT
    return made


def run(made, rounds=50):
    for _ in range(rounds):
        if not made.round():
            return
    raise AssertionError("The filler never finished")


def add(catalogue, *works, source="nga"):
    """Works already listed and with their thumbnail."""
    catalogue.progress(source)
    catalogue.save(source, Step({}, list(works)), now=NIGHT)
    for item in works:
        catalogue.put_thumb(catalogue.get(item["source"], item["source_id"]), b"webp")


def ids(works):
    return [item["source_id"] for item in works]


# Filling


def test_a_night_lists_the_works_and_stores_their_thumbnails(catalogue):
    run(fill(catalogue, Museum("nga", [[work(1), work(2)], [work(3)]])))
    assert ids(catalogue.browse()) == ["1", "2", "3"]
    stored = catalogue.thumb_path("nga", "3")
    assert stored == catalogue.root / "thumbs/nga/03/3.webp"
    with Image.open(stored) as picture:
        assert (picture.format, picture.size) == ("WEBP", (400, 300))
    found = catalogue.get("nga", "1")
    assert (found["category"], found["epoch"], found["department"]) == ("landscapes", "1800-1869", "French")
    assert (found["width"], found["license"], found["source_url"]) == (6000, "CC0", "https://example.org/1")


def test_a_restart_goes_on_where_the_listing_stopped(catalogue):
    museum = Museum("nga", [[work(1)], [work(2)], [work(3)]])
    fill(catalogue, museum).round()
    museum.error = FetchError("down", status=500)
    fill(catalogue, museum).round()  # the step fails: nothing is lost
    museum.error = None
    again = Catalogue(catalogue.root)
    run(fill(again, museum, now=NIGHT + 3600))
    assert museum.asked_pages == [0, 1, 1, 2]
    assert ids(again.browse()) == ["1", "2", "3"]


def test_one_museum_that_fails_does_not_hold_back_the_others_and_is_left_alone(catalogue):
    broken, fine = Museum("met", [[work(1)]]), Museum("nga", [[work(1)], [work(2)]])
    broken.error = FetchError("limit", status=429)
    now = [NIGHT]
    made = fill(catalogue, broken, fine, now=lambda: now[0])
    run(made)
    assert ids(catalogue.browse()) == ["1", "2"] and broken.asked_pages == [0]
    now[0] += filler.REFUSED_PAUSE + 1
    run(made)
    assert broken.asked_pages == [0, 0]
    assert catalogue.progress("met")["retry_at"] == now[0] + 2 * filler.REFUSED_PAUSE  # longer each time


def test_an_unexpected_error_of_one_museum_stops_nothing(catalogue):
    broken, fine = Museum("met", [[]]), Museum("nga", [[work(1)]])
    broken.error = RuntimeError("bug")
    run(fill(catalogue, broken, fine))
    assert ids(catalogue.browse()) == ["1"]


def test_nothing_is_done_by_day_or_for_a_museum_the_household_turned_off(catalogue):
    museum = Museum("nga", [[work(1)]])
    assert not fill(catalogue, museum, now=NOON).round()
    made = fill(catalogue, museum)
    made.settings = lambda: ([], STRICT, "UTC")
    assert not made.round()
    assert museum.asked_pages == []


@pytest.mark.parametrize("hour, zone, expected", [(0, "UTC", False), (1, "UTC", True), (6, "UTC", False),
                                                  (23, "Asia/Tokyo", False), (17, "Asia/Tokyo", True)])
def test_the_night_is_the_household_s(catalogue, hour, zone, expected):
    clock = datetime.fromisoformat(f"2026-12-12T{hour:02d}:30:00+00:00").timestamp
    assert Filler(catalogue, lambda: ([], STRICT, zone), clock=clock).night() is expected


def test_a_full_disk_stops_everything_and_a_full_folder_the_thumbnails(catalogue, monkeypatch):
    museum = Museum("nga", [[work(1)]])
    assert not fill(catalogue, museum, free=filler.RESERVE - 1).round()
    assert museum.asked_pages == []
    monkeypatch.setattr(filler, "CAP", 0)
    run(fill(catalogue, museum))
    assert catalogue.get("nga", "1")["thumb_bytes"] is None and not catalogue.thumbs.exists()


def test_a_picture_that_cannot_be_read_waits_for_another_night(catalogue):
    asked = []

    def fetch(url, **_):
        asked.append(url)
        if url.endswith("/1.jpg"):
            raise FetchError("missing", status=404)
        return jpeg()
    now = [NIGHT]
    made = fill(catalogue, Museum("nga", [[work(1), work(2)]]), fetch=fetch, now=lambda: now[0])
    run(made)
    assert ids(catalogue.browse()) == ["2"] and len(asked) == 2
    now[0] += 86_400
    run(made)
    assert len(asked) == 3


def test_a_refusal_of_the_image_server_costs_no_try_and_spares_the_listing(catalogue):
    asked = []

    def fetch(url, **_):
        asked.append(url)
        raise FetchError("limit", status=429)
    museum = Museum("nga", [[work(1)], [work(2)], [work(3)]])
    run(fill(catalogue, museum, fetch=fetch))
    assert museum.asked_pages == [0, 1, 2] and len(asked) == 1
    assert catalogue.get("nga", "1")["thumb_tries"] == 0


def test_one_picture_refused_for_ever_does_not_hold_back_the_others(catalogue):
    def fetch(url, **_):
        if url.endswith("/1.jpg"):
            raise FetchError("forbidden", status=403)
        return jpeg()
    now = [NIGHT]
    made = fill(catalogue, Museum("nga", [[work(number, highlight=number == 1) for number in range(1, 20)]]),
                fetch=fetch, now=lambda: now[0])
    for _ in range(10):
        run(made)
        now[0] += filler.LONGEST_PAUSE
        made.night = lambda: True
    assert catalogue.count() == 18


def test_a_thumbnail_already_on_disk_is_not_downloaded_again(catalogue):
    museum = Museum("nga", [[work(1)]])
    run(fill(catalogue, museum))
    catalogue.path.unlink()  # the catalogue may be deleted: it fills itself again
    run(fill(Catalogue(catalogue.root), museum, fetch=lambda *_, **__: pytest.fail("downloaded")))
    assert ids(catalogue.browse()) == ["1"]


def test_a_changed_picture_gets_a_new_thumbnail(catalogue):
    add(catalogue, work(1))
    catalogue.save("nga", Step({}, [work(1, title="Same picture")]), now=NIGHT)
    assert catalogue.get("nga", "1")["thumb_bytes"]
    catalogue.save("nga", Step({}, [work(1, small="https://example.org/new.jpg")]), now=NIGHT)
    assert catalogue.get("nga", "1")["thumb_bytes"] is None and not catalogue.thumb_path("nga", "1").exists()


def listed(catalogue, *works, seen=()):
    """One complete listing."""
    catalogue.progress("nga")
    catalogue.begin("nga", complete=True, now=NIGHT)
    catalogue.save("nga", Step(None, list(works), seen=list(seen)), now=NIGHT)


def test_a_work_missing_from_two_complete_listings_is_removed_with_its_thumbnail(catalogue):
    works = [work(number) for number in range(1, 5)]
    listed(catalogue, *works)
    catalogue.put_thumb(catalogue.get("nga", "1"), b"webp")
    listed(catalogue, *works[2:], seen=["2"])
    assert catalogue.get("nga", "1")
    listed(catalogue, *works[2:], seen=["2"])
    assert catalogue.get("nga", "1") is None and catalogue.get("nga", "2")
    assert not catalogue.thumb_path("nga", "1").exists()


def test_a_list_that_lost_most_works_removes_nothing(catalogue):
    listed(catalogue, *[work(number) for number in range(1, 5)])
    for _ in range(3):
        listed(catalogue, work(1))
    assert catalogue.get("nga", "4")


def test_a_damaged_catalogue_is_made_again(tmp_path):
    (tmp_path / "index.sqlite3").write_bytes(b"not a database" * 100)
    assert Catalogue(tmp_path).browse() == []


def test_new_rules_file_the_works_again_without_the_museums(catalogue, monkeypatch):
    add(catalogue, work(1), work(2), work(3))
    while catalogue.file_again():
        pass
    monkeypatch.setattr(rules, "VERSION", rules.VERSION + 1)
    monkeypatch.setattr(rules, "categories", lambda item: ["animals"])
    assert catalogue.file_again(batch=2) and catalogue.file_again(batch=2)
    assert not catalogue.file_again(batch=2)
    assert catalogue.facets()["categories"] == {"animals": 3}


# "Fill now": one series by day


def by_day(catalogue, *museums, **options):
    return fill(catalogue, *museums, now=options.pop("now", NOON), **options)


def finish(made, turns=100):
    for _ in range(turns):
        if made.series is None:
            return
        made.tick()
    raise AssertionError("The series never finished")


def test_fill_now_lists_and_shows_works_by_day(catalogue):
    museum = Museum("nga", [[work(1), work(2)]])
    made = by_day(catalogue, museum)
    made.tick()
    assert museum.asked_pages == []
    assert made.fill_now() and made.wake.is_set()
    made.tick()
    assert ids(catalogue.browse()) == []  # the listing comes first, its pictures in the next round
    made.tick()
    assert ids(catalogue.browse()) == ["1", "2"]
    finish(made)


def test_a_series_stops_at_its_goal_for_each_museum(catalogue, monkeypatch):
    monkeypatch.setattr(filler, "SERIES", 3)
    nga = Museum("nga", [[work(number) for number in range(start, start + 4)] for start in (1, 5, 9)])
    met = Museum("met", [[work(1)]])
    made = by_day(catalogue, nga, met)
    made.fill_now()
    made.tick()
    made.tick()
    assert made.series == {"nga": 3, "met": 1}
    finish(made)
    assert catalogue.count(sources=["nga"]) == 3 and catalogue.count(sources=["met"]) == 1
    assert nga.asked_pages == [0, 1]  # nothing more is asked of a museum once it has its works
    made.fill_now()  # the next series takes as many again
    finish(made)
    assert catalogue.count(sources=["nga"]) == 6


def test_each_series_adds_200_new_works_of_the_nga_and_explorer_counts_them(catalogue, monkeypatch):
    def browse(after, limit):  # as providers/nga.py: the works that follow an ID
        return [(number, {**work(number), "thumb": f"https://api.nga.gov/iiif/{number}/full/!640,640/0/default.jpg"})
                for number in range(after + 1, min(after + limit, 700) + 1)]
    monkeypatch.setattr(listings.nga, "browse", browse)
    monkeypatch.setattr(listings.nga, "updated_at", lambda: 1000.0)
    asked = []

    def fetch(url, **_):
        asked.append(url)
        if "/7/" in url:  # a picture that fails takes no place in the series
            raise FetchError("gone", status=404)
        return jpeg((8, 6))
    made = by_day(catalogue, listings.NGA(), fetch=fetch)
    assert filler.SERIES == 200
    before = set()
    for total in (200, 400, 600, 699):  # the last series takes what is left
        made.fill_now()
        finish(made)
        shown = set(ids(catalogue.browse(limit=1000)))
        assert before < shown and len(shown) == total == catalogue.count(sources=["nga"])
        assert made.report["added"] == len(shown - before)
        before = shown
    assert len(asked) == len(set(asked)) == 700  # no picture is asked twice
    assert catalogue.progress("nga")["complete_at"]  # the list went past its first 200 works, to its end


def test_a_thumbnail_already_there_or_failed_is_not_counted_as_added(catalogue, monkeypatch):
    monkeypatch.setattr(filler, "SERIES", 3)
    for number in (1, 2):  # files of an earlier catalogue: they show again, but the series did not bring them
        path = catalogue.thumb_path("nga", str(number))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"webp")

    def fetch(url, **_):
        if url.endswith("/3.jpg"):
            raise FetchError("gone", status=404)
        return jpeg()
    made = by_day(catalogue, Museum("nga", [[work(number) for number in range(1, 13)]]), fetch=fetch)
    made.fill_now()
    finish(made)
    assert made.report["added"] == 3 and ids(catalogue.browse()) == ["1", "2", "4", "5", "6"]
    made.fill_now()
    finish(made)
    assert made.report["added"] == 3 and catalogue.count() == 8


def test_a_series_says_which_museum_has_nothing_more(catalogue, monkeypatch, caplog):
    monkeypatch.setattr(filler, "SERIES", 3)
    nga = Museum("nga", [[work(number) for number in range(1, 6)]])
    made = by_day(catalogue, nga, Museum("met", [[work(1), work(2)]]))
    made.fill_now()
    finish(made)
    assert made.report == {"added": 5, "failed": [], "empty": ["met"]}
    with caplog.at_level("INFO"):
        made.fill_now()
        finish(made)
    assert made.report == {"added": 2, "failed": [], "empty": ["nga", "met"]}
    assert "nothing more to add: nga, met" in caplog.text


def test_a_full_folder_is_not_a_museum_with_nothing_more(catalogue, monkeypatch):
    monkeypatch.setattr(filler, "CAP", 0)
    made = by_day(catalogue, Museum("nga", [[work(1)]]))
    made.fill_now()
    finish(made)
    assert made.report["empty"] == []


def test_only_one_series_runs_at_a_time(catalogue):
    made = by_day(catalogue, Museum("nga", [[work(1)]]))
    assert made.fill_now()
    made.tick()
    assert not made.fill_now()
    finish(made)
    assert made.fill_now()


def test_there_is_no_series_at_night_which_goes_on_as_before(catalogue, monkeypatch):
    monkeypatch.setattr(filler, "SERIES", 1)
    museum = Museum("nga", [[work(1), work(2)], [work(3)]])
    made = fill(catalogue, museum)
    assert not made.fill_now() and made.series is None
    run(made)
    assert ids(catalogue.browse()) == ["1", "2", "3"]


def test_a_series_still_running_at_night_does_not_hold_the_night_back(catalogue, monkeypatch):
    monkeypatch.setattr(filler, "SERIES", 1)
    now = [NOON]
    nga = Museum("nga", [[work(1), work(2)], [work(3)]])
    made = by_day(catalogue, nga, now=lambda: now[0])
    made.fill_now()
    now[0] = NIGHT
    for _ in range(5):
        made.tick()
    assert made.series is None and ids(catalogue.browse()) == ["1", "2", "3"]


def test_fill_now_asks_a_waiting_museum_again(catalogue):
    met = Museum("met", [[work(1)]])
    met.error = FetchError("limit", status=429)
    now = [NOON]
    made = by_day(catalogue, met, now=lambda: now[0])
    made.fill_now()
    finish(made)
    assert catalogue.progress("met")["retry_at"] > now[0]
    met.error = None
    made.fill_now()  # asked at once, without waiting for the pause to end
    finish(made)
    assert ids(catalogue.browse()) == ["1"]


@pytest.mark.parametrize("error", [socket.gaierror(-3, "Temporary failure in name resolution"), TimeoutError(),
                                   ConnectionResetError(), OSError(errno.ENETUNREACH, "unreachable")])
def test_a_passing_network_error_is_tried_again_in_minutes_then_less_often(catalogue, error):
    met = Museum("met", [[work(1)]])
    met.error = error
    catalogue.progress("met")
    for _ in range(12):  # many failures of earlier days must not make this one wait for hours
        catalogue.fail("met", "earlier", 0)
    now = [NIGHT]
    made = fill(catalogue, met, now=lambda: now[0])
    pauses = []
    for _ in range(10):
        made.round()
        pauses.append(catalogue.progress("met")["retry_at"] - now[0])
        now[0] += pauses[-1] + 1
        made.night = lambda: True
    assert pauses[:4] == [120, 240, 480, 960]
    assert pauses == sorted(pauses) and pauses[-1] == filler.LONGEST_PAUSE


def test_a_series_waits_for_a_museum_the_network_cut_off(catalogue):
    met, nga = Museum("met", [[work(1)]]), Museum("nga", [[work(2)]])
    met.error = socket.gaierror(-3, "no name")
    now = [NOON]
    made = by_day(catalogue, met, nga, now=lambda: now[0])
    made.fill_now()
    for _ in range(4):
        made.tick()
    assert made.series is not None and made.states(["met", "nga"]) == {"met": ("waiting", NOON + 120), "nga": ("ok", None)}
    met.error = None
    now[0] += 121
    finish(made)
    assert catalogue.count() == 2 and made.states(["met"]) == {"met": ("ok", None)}
    assert made.report == {"added": 2, "failed": [], "empty": ["met", "nga"]}


def test_a_series_gives_up_on_a_museum_that_stays_unreachable_and_says_so(catalogue, caplog):
    met, nga = Museum("met", [[work(1)]]), Museum("nga", [[work(2)]])
    met.error = TimeoutError()
    now = [NOON]
    made = by_day(catalogue, met, nga, now=lambda: now[0])
    made.fill_now()
    for _ in range(30):
        if made.series is not None:
            made.tick()
            now[0] += 120
    assert made.series is None and len(met.asked_pages) == filler.QUICK_TRIES + 1
    assert made.report == {"added": 1, "failed": ["met"], "empty": ["nga"]}
    assert made.states(["met"]) == {"met": ("down", None)}
    assert "did not answer: met" in caplog.text


def test_a_network_cut_costs_the_pictures_no_try(catalogue):
    cut = [True]

    def fetch(url, **_):
        if cut[0]:
            raise TimeoutError
        return jpeg()
    now = [NOON]
    made = by_day(catalogue, Museum("nga", [[work(1), work(2)]]), fetch=fetch, now=lambda: now[0])
    made.fill_now()
    made.tick()
    made.tick()
    assert catalogue.get("nga", "1")["thumb_tries"] == 0
    cut[0] = False
    now[0] += 121
    finish(made)
    assert catalogue.count() == 2


def test_a_museum_that_waits_by_day_is_next_asked_at_night(catalogue):
    met = Museum("met", [[work(1)]])
    met.error = FetchError("limit", status=429)
    made = by_day(catalogue, met)
    made.fill_now()
    finish(made)
    assert made.states(["met"]) == {"met": ("waiting", datetime(2026, 12, 13, 1, 0).timestamp())}


def test_the_thread_takes_a_series_at_once(catalogue):
    made = by_day(catalogue, Museum("nga", [[work(1)]]))  # its next look would be in a minute
    done = threading.Event()
    made.fetch = lambda url, **_: done.set() or jpeg()
    made.start()
    made.fill_now()
    assert done.wait(5)
    made.stop()
    made.thread.join(5)
    assert not made.thread.is_alive()


def test_the_thread_starts_and_stops(catalogue):
    made = fill(catalogue, Museum("nga", [[work(1)]]), delay=0)
    made.start()
    made.stop()
    made.thread.join(5)
    assert not made.thread.is_alive()


def test_the_app_has_the_filler_but_does_not_start_it(tmp_path):
    app = create_app(tmp_path, demo=True, testing=True)
    made = app.extensions["explorer"]
    enabled, content, zone = made.settings()
    assert "nga" in enabled and content == STRICT and zone == "UTC"
    assert made.thread is None and not (tmp_path / "explorer").exists()


# The same filters as the search


@pytest.mark.parametrize("changes, doubt", [
    ({"width": 3000, "height": 2000}, "4k"), ({"width": None, "height": None}, "size"),
    ({"license": "BY"}, "license"), ({"work_type": None}, "type"),
    ({"width": 3000, "height": 2000, "subjects": []}, "content 4k"),
    ({"width": None, "height": None, "subjects": []}, "content size"),
    ({"license": "BY", "subjects": []}, "content license"), ({"work_type": None, "subjects": []}, "type content"),
])
def test_a_work_the_search_would_refuse_is_kept_but_never_shown_nor_downloaded(catalogue, changes, doubt):
    run(fill(catalogue, Museum("nga", [[work(1, **changes)]]), fetch=lambda *_, **__: pytest.fail("downloaded")))
    assert catalogue.get("nga", "1")["doubts"] == doubt
    assert catalogue.browse(content=ContentFilter(frozenset(), frozenset())) == []


def test_a_work_without_subjects_is_browsed_and_counted_but_never_chosen_by_the_app(catalogue):
    add(catalogue, work(1), work(2, subjects=[], begin_year=1650, end_year=1660, department="Dutch"))
    assert ids(catalogue.browse()) == ids(catalogue.covers(5)) == ["1", "2"]
    assert catalogue.count() == 2 and catalogue.count(described=True) == 1
    facets = catalogue.facets()
    assert facets["sources"] == {"nga": 2} and facets["categories"] == {"landscapes": 2}
    assert catalogue.facets(described=True)["sources"] == {"nga": 1}
    assert catalogue.narrowing() == ({"1600-1699": 1, "1800-1869": 1}, {"nga": {"Dutch": 1, "French": 1}})
    assert [item["source_id"] for item, _filed, _themes in catalogue.suggestible()] == ["1"]
    assert catalogue.pick("museum:nga", ["nga"], lambda _source, number: number != "1") is None


def test_the_title_of_a_work_without_subjects_still_follows_the_content_filter(catalogue):
    add(catalogue, work(1, title="Nude", subjects=[]), work(2, title="Battle", subjects=[]),
        work(3, title="Battle", subjects=[], work_type="photograph"))
    assert ids(catalogue.browse()) == ["2"] and catalogue.count() == 1
    assert ids(catalogue.browse(content=ContentFilter(frozenset({"violence"}), frozenset()))) == ["1", "3"]


def test_a_catalogue_already_filled_only_downloads_the_thumbnails_of_its_works_without_subjects(catalogue):
    museum = Museum("nga", [[work(1), work(2, subjects=[]), work(3, title="Nude", subjects=[])]])
    catalogue.progress("nga")
    catalogue.begin("nga", complete=True, now=NIGHT)
    catalogue.save("nga", Step(None, museum.pages[0]), now=NIGHT)
    catalogue.put_thumb(catalogue.get("nga", "1"), b"webp")
    asked = []
    run(fill(Catalogue(catalogue.root), museum, fetch=lambda url, **_: asked.append(url) or jpeg()))
    assert asked == ["https://example.org/2.jpg"] and museum.asked_pages == []
    assert ids(catalogue.browse()) == ["1", "2"]


def test_the_content_filter_is_applied_when_browsing(catalogue):
    add(catalogue, work(1, title="Nude"), work(2, title="Battle"), work(3, title="Battle", work_type="photograph"))
    assert ids(catalogue.browse()) == ["2"]
    assert ids(catalogue.browse(content=ContentFilter(frozenset(), frozenset()))) == ["1", "2", "3"]
    assert catalogue.count(content=ContentFilter(frozenset({"nudity", "violence"}), frozenset())) == 1


# Browsing


def test_museums_take_turns_and_their_best_known_works_come_first(catalogue):
    add(catalogue, *(work(number, source="commons") for number in range(1, 5)), source="commons")
    add(catalogue, work(7), work(8, highlight=True))
    assert [(item["source"], item["source_id"]) for item in catalogue.browse(limit=4)] == [
        ("commons", "1"), ("nga", "8"), ("commons", "2"), ("nga", "7")]
    assert ids(catalogue.browse(limit=4, offset=4)) == ["3", "4"]


def test_works_are_found_by_category_epoch_department_museum_and_shape(catalogue):
    add(catalogue, work(1), work(2, title="Ships", subjects=["marine"], begin_year=1650, end_year=1660),
        work(3, title="Untitled", subjects=["abstract"], department="Dutch", width=4000, height=6000))
    assert ids(catalogue.browse(category="sea")) == ["2"]
    assert ids(catalogue.browse(category="other")) == ["3"]
    assert ids(catalogue.browse(epoch="1600-1699")) == ["2"]
    assert ids(catalogue.browse(department="Dutch")) == ["3"]
    assert ids(catalogue.browse(orientation="landscape")) == ["1", "2"]
    assert catalogue.browse(sources=["met"]) == []
    facets = catalogue.facets()
    assert facets["categories"] == {"sea": 1, "landscapes": 1, "other": 1}
    assert facets["sources"] == {"nga": 3} and facets["departments"] == {"nga": {"French": 2, "Dutch": 1}}


def test_the_works_a_category_is_the_main_one_of_come_first(catalogue):
    add(catalogue, work(1, title="Portrait by a River", highlight=True), work(2))
    add(catalogue, work(3, title="Saint by a River", source="met"), source="met")
    assert ids(catalogue.browse(category="landscapes")) == ["2", "3", "1"]
    assert ids(catalogue.browse()) == ["3", "1", "2"]


def test_a_small_collection_is_not_offered(catalogue):
    add(catalogue, *(work(number, artist="Claude Monet") for number in range(1, 40)))
    assert catalogue.facets()["collections"] == {}
    add(catalogue, work(40, artist="Claude Monet"))
    assert catalogue.facets()["collections"] == {"impressionists": 40}
    assert catalogue.count(collection="impressionists") == 40


@pytest.mark.parametrize("source, number", [("nga", "../1"), ("../nga", "1"), ("nga", "1/2"), ("nga", "")])
def test_only_a_museum_and_a_number_make_a_path(catalogue, source, number):
    with pytest.raises(ValueError):
        catalogue.thumb_path(source, number)


# The rules


@pytest.mark.parametrize("changes, expected", [
    ({"title": "Portrait of a Man", "subjects": ["flower"]}, "portraits"),
    ({"title": "Untitled", "subjects": ["Iconclass 25H133"]}, "sea"),
    ({"title": "Untitled", "subjects": ["Iconclass 25H1"]}, "landscapes"),
    ({"title": "Untitled", "subjects": ["Iconclass 41E"]}, "still-life"),
    ({"title": "Men", "work_type": "photograph"}, "photographs"),
    ({"title": "Fan", "source": "commons", "subjects": ["Collections of the Palace Museum"]}, None),
    ({"title": "Composition", "subjects": ["abstract"]}, None),
])
def test_the_main_category(changes, expected):
    assert next(iter(rules.categories(work(1, **changes))), None) == expected


def test_asian_art_is_a_second_category():
    assert rules.categories(work(1, source="met", department="Asian Art")) == ["landscapes", "asia"]


@pytest.mark.parametrize("text, expected", [
    ("c. 1655 - c. 1660", (1655, 1660)), ("17th century", (1600, 1699)), ("1885", (1885, 1885)),
    ("2012-05-03 (according to Exif data)", (None, None)), ("unknown", (None, None)), ("300 BC", (None, None)),
    ("9999", (None, None)),
])
def test_years_of_a_free_text(text, expected):
    assert rules.years(text) == expected


@pytest.mark.parametrize("begin, end, expected", [
    (1390, 1420, "1400-1599"), (1600, 1699, "1600-1699"), (1500, 1700, None), (None, None, None), (2000, 2000, "since-1915"),
])
def test_the_epoch_is_that_of_the_middle(begin, end, expected):
    assert rules.epoch(begin, end) == expected


def test_collections_follow_their_rules():
    def of(**changes):
        item = work(1, **changes)
        return rules.collections(item, rules.categories(item))
    assert of(artist="Édouard Manet") == ["impressionists"]
    assert of(artist="After Claude Monet") == []
    assert of(source="rijks", begin_year=1650, end_year=1650, highlight=True) == ["dutch-golden-age", "masterpieces"]
    assert of(work_type="photograph", begin_year=1880, end_year=1880) == ["early-photography"]
    assert of(title="Winter Landscape in Venice") == ["winter", "venice"]
    assert of(artist="Winslow Homer", title="Ships", subjects=["seascape"]) == ["seaside", "american-wilderness"]


# The museums


def task(catalogue, cursor=None, **changes):
    return Task(**{"catalogue": catalogue, "cursor": cursor or {}, "complete": True, "since": 0, "errors": 0,
                   "folder": catalogue.root, "wait": lambda seconds: None, **changes})


RIJKS_RECORD = """<record><header><identifier>https://id.rijksmuseum.nl/{id}</identifier>
<setSpec>261208</setSpec><setSpec>260214</setSpec><setSpec>26199</setSpec></header><metadata>
<rdf:RDF xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/"
 xmlns:edm="http://www.europeana.eu/schemas/edm/" xmlns:ore="http://www.openarchives.org/ore/terms/"
 xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" xmlns:skos="http://www.w3.org/2004/02/skos/core#">
<ore:Aggregation><edm:isShownBy rdf:resource="https://iiif.micr.io/i{id}/full/max/0/default.jpg"/>
<edm:rights rdf:resource="{rights}"/></ore:Aggregation>
<edm:ProvidedCHO><dcterms:created xml:lang="en">c. 1655 - c. 1660</dcterms:created>
<dc:type rdf:resource="t"/><dc:creator rdf:resource="vermeer"/><dc:subject rdf:resource="sitter"/>
<dc:subject rdf:resource="beach"/><dc:title xml:lang="nl">Strand</dc:title><dc:title xml:lang="en">Beach</dc:title>
</edm:ProvidedCHO>
<edm:Agent rdf:about="vermeer"><skos:prefLabel xml:lang="en">Johannes Vermeer</skos:prefLabel></edm:Agent>
<edm:Agent rdf:about="sitter"><skos:prefLabel xml:lang="en">A Sitter</skos:prefLabel></edm:Agent>
<skos:Concept rdf:about="t"><skos:prefLabel xml:lang="en">{kind}</skos:prefLabel></skos:Concept>
<skos:Concept rdf:about="beach"><skos:exactMatch rdf:resource="https://iconclass.org/25H133"/></skos:Concept>
<skos:Concept rdf:about="https://id.rijksmuseum.nl/26199"><skos:prefLabel xml:lang="nl">Vanmour serie</skos:prefLabel>
</skos:Concept></rdf:RDF></metadata></record>"""
PUBLIC = "http://creativecommons.org/publicdomain/mark/1.0/"


def oai(*records, token="", error=""):
    body = "".join(records)
    failed = f'<error code="{error}"/>' if error else ""
    return (f'<OAI-PMH xmlns="http://www.openarchives.org/OAI/2.0/">{failed}<ListRecords>{body}'
            f"<resumptionToken>{token}</resumptionToken></ListRecords></OAI-PMH>").encode()


@pytest.fixture
def rijks(monkeypatch):
    """Answers with ``pages`` in turn; ``asked`` has the addresses."""
    class Server:
        pages, asked, sizes = [], [], []

    server = Server()
    server.asked, server.sizes = [], []
    monkeypatch.setattr(listings, "fetch", lambda url, **_: server.asked.append(url) or server.pages.pop(0))
    monkeypatch.setattr(listings, "get_json", lambda url, **_: server.sizes.append(url) or {"width": 6000, "height": 4000})
    return server


def test_the_rijksmuseum_list_gives_whole_works(catalogue, rijks):
    record = RIJKS_RECORD.format(id=1, rights=PUBLIC, kind="painting")
    rijks.pages = [oai(record, RIJKS_RECORD.format(id=2, rights="http://rightsstatements.org/vocab/InC/1.0/", kind="painting"),
                       RIJKS_RECORD.format(id=3, rights=PUBLIC, kind="cabinet photograph"), token="next=1"), oai(record)]
    step = listings.Rijks().step(task(catalogue))
    assert step.cursor == {"token": "next=1"} and step.gone == ["2", "3"]
    [item] = step.works
    assert (item["title"], item["artist"], item["license"]) == ("Beach", "Johannes Vermeer", "PD")
    assert (item["begin_year"], item["end_year"], item["department"], item["highlight"]) == (1655, 1660, "Vanmour serie", True)
    assert item["subjects"] == ["Iconclass 25H133"] and (item["width"], item["height"]) == (3840, 2560)
    assert item["small"] == "https://iiif.micr.io/i1/full/!400,400/0/default.jpg"
    catalogue.progress("rijks")
    catalogue.save("rijks", step, now=NIGHT)
    step = listings.Rijks().step(task(catalogue, step.cursor))
    assert step.cursor is None and "resumptionToken=next%3D1" in rijks.asked[1]
    assert step.works[0]["width"] == 3840 and len(rijks.sizes) == 1  # its size is known already


def test_the_rijksmuseum_is_asked_for_changes_only_and_an_old_token_starts_again(catalogue, rijks):
    rijks.pages = [oai(error="noRecordsMatch"), oai(error="badResumptionToken")]
    museum = listings.Rijks()
    assert museum.step(task(catalogue, complete=False, since=NIGHT)) == Step(None)
    assert "from=2026-12-" in rijks.asked[0]
    assert museum.step(task(catalogue, {"token": "old"})) == Step({})


def met_list(path, rows):
    with open(path, "w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerows([["Object ID", "Is Public Domain", "Classification", "Object Name"], *rows])


def test_the_met_reads_the_paintings_and_photographs_of_its_list(catalogue, monkeypatch):
    def download(url, path, **_):
        met_list(path, [[1, "True", "Paintings", ""], [2, "True", "", "Photograph"], [3, "True", "Coins", "Coin"],
                        [4, "False", "Paintings", ""], [5, "True", "Paintings", ""]])

    def record(number):
        if number == "5":
            raise FetchError("limit", status=403)
        return {"isPublicDomain": number == "1", "primaryImage": "https://images.metmuseum.org/a.jpg", "title": "River",
                "classification": "Paintings", "objectBeginDate": 1850, "objectEndDate": 1855,
                "department": "Asian Art", "isHighlight": True, "tags": [{"term": "Rivers"}]}
    monkeypatch.setattr(listings, "download", download)
    monkeypatch.setattr(met, "record", record)
    monkeypatch.setattr(met, "image_size", lambda url: {"width": 5000, "height": 3000})
    catalogue.progress("met")
    museum = listings.Met()
    step = museum.step(task(catalogue))
    assert step.queue == ["1", "2", "5"] and step.cursor == {"stage": "read"}
    assert not list(catalogue.root.glob("*.part"))
    catalogue.save("met", step, now=NIGHT)
    waits = []
    museum.asked = None
    step = museum.step(task(catalogue, step.cursor, wait=waits.append))
    assert waits == [] and not museum.ready()  # the next batch waits for its turn
    assert (ids(step.works), step.gone, step.unread) == (["1"], ["2"], ["5"])
    assert (step.works[0]["department"], step.works[0]["end_year"], step.works[0]["highlight"]) == ("Asian Art", 1855, True)
    catalogue.save("met", step, now=NIGHT)
    with pytest.raises(FetchError):  # nobody answers any more: the step is made again later
        museum.step(task(catalogue, step.cursor))
    for _ in range(3):
        step = museum.step(task(catalogue, {"stage": "read"}, errors=listings.MAX_TRIES))
        catalogue.save("met", step, now=NIGHT)
    assert museum.step(task(catalogue, {"stage": "read"})) == Step(None)  # given up until the next complete list


def test_the_met_queues_what_changed(catalogue, monkeypatch):
    asked = []
    monkeypatch.setattr(listings, "fetch", lambda url, **_: asked.append(url) or json.dumps({"objectIDs": [7, 8]}).encode())
    step = listings.Met().step(task(catalogue, complete=False, since=NIGHT))
    assert step.queue == ["7", "8"] and "metadataDate=2026-12-" in asked[0]


def test_commons_cuts_a_range_too_large_to_be_listed(catalogue, monkeypatch):
    monkeypatch.setattr(commons, "count", lambda kind, low, high: 23_000 if high > 4000 else 8_000)
    pages = {0: ([], True), 50: ([], False)}
    monkeypatch.setattr(commons, "browse", lambda kind, low, high, offset, limit: pages[offset])
    museum, start = listings.Commons(), {"ranges": [("painting", 3840, 4200), ("photograph", 3658, 3700)]}
    step = museum.step(task(catalogue, start))
    assert step.cursor["ranges"] == [("painting", 3840, 4020), ("painting", 4021, 4200), ("photograph", 3658, 3700)]
    step = museum.step(task(catalogue, {"ranges": [["painting", 3840, 3930]]}))
    assert step.cursor == {"ranges": [("painting", 3840, 3930)], "offset": 0}
    step = museum.step(task(catalogue, step.cursor))
    assert step.cursor["offset"] == 50
    assert museum.step(task(catalogue, step.cursor)).cursor is None


def test_commons_calls_are_spaced_without_holding_other_searches(catalogue, monkeypatch):
    waits = []
    monkeypatch.setattr(commons, "SPACING", 0)
    monkeypatch.setattr(commons, "get_json", lambda url, **_: {"query": {"searchinfo": {"totalhits": 5}}})
    museum = listings.Commons()
    assert museum.ready()
    for _ in range(2):
        museum.step(task(catalogue, wait=waits.append))
    assert len(waits) == 1 and 5 < waits[0] <= museum.SPACING and not museum.ready()
    commons.count("painting", 1, 2)  # another thread, or a search: no wait
    assert len(waits) == 1


def test_a_commons_work_names_its_museum(catalogue):
    item = {**work(1), "source": "commons", "thumb": "https://upload.wikimedia.org/a/960px-a.jpg", "year": "1650",
            "categories": ["1650s paintings", "Paintings by Vermeer in the Mauritshuis Museum"]}
    made = listings.Commons()._work(item)
    assert made["department"] == "Mauritshuis Museum" and made["small"].endswith("/500px-a.jpg")
    assert (made["begin_year"], "categories" in made) == (1650, False)


# A long download


def test_a_download_cut_short_is_continued(monkeypatch, tmp_path):
    body, asked = b"0123456789", []

    class Response:
        def __init__(self, start):
            self.status = 206 if start else 200
            self.stream = io.BytesIO(body[start:start + 4])
            self.headers = {"Content-Length": str(len(body) - start), "ETag": '"a"', "Content-Range": f"bytes {start}-9/10"}

        def getheader(self, name):
            return self.headers.get(name)

        def read(self, amount):
            return self.stream.read(amount)

    class Connection:
        def __init__(self, *args):
            pass

        def request(self, method, target, headers):
            asked.append((headers.get("Range"), headers.get("If-Range")))

        def getresponse(self):
            return Response(int((asked[-1][0] or "bytes=0-")[6:-1]))

        def close(self):
            pass

    monkeypatch.setattr(network, "PinnedHTTPS", Connection)
    monkeypatch.setattr(network, "public_address", lambda *args: "192.0.2.10")
    target = Path(tmp_path / "file")
    network.download("https://example.org/a", target, hosts={"example.org"}, limit=100, resumes=5)
    assert target.read_bytes() == body
    assert asked == [(None, None), ("bytes=4-", '"a"'), ("bytes=8-", '"a"')]
    with pytest.raises(FetchError, match="incomplete"):
        network.download("https://example.org/a", target, hosts={"example.org"}, limit=100, resumes=1)


def test_the_index_is_private_and_has_its_schema_number(catalogue):
    catalogue.browse()
    assert catalogue.path.stat().st_mode & 0o777 == 0o600
    with closing(sqlite3.connect(catalogue.path)) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 1


def test_the_met_leaves_prints_out_of_explorer(catalogue, monkeypatch, tmp_path):
    """A search offers the Met's prints; Explorer holds paintings and photographs only."""
    path = tmp_path / "met.csv"
    met_list(path, [[1, "True", "Paintings", ""], [2, "True", "Prints", "Print"]])
    assert listings.Met()._listed(path) == ["1"]
    monkeypatch.setattr(met, "record", lambda number: {
        "isPublicDomain": True, "primaryImage": "https://images.metmuseum.org/a.jpg", "title": "Wave",
        "classification": "Prints", "objectName": "Print"})
    assert listings.Met()._object("2") is None
