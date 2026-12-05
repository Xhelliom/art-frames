"""How often the daily artwork changes: every 1, 3 or 6 hours, or once a day (the default)."""

import html
import json
import re
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from test_app_schedule import three_apps, write  # noqa: F401  (a fixture)
from test_web import PASSWORD, auth, csrf

from art_frames import artwork
from art_frames.config import Config
from art_frames.controller import Controller
from art_frames.site import SNAPSHOT_PATH, art_day, art_period, snapshot
from art_frames.television import Television
from art_frames.web import create_app

FRENCH = {"Accept-Language": "fr-CH,fr;q=0.9"}


def at(text, zone="UTC"):
    return datetime.fromisoformat(text).replace(tzinfo=ZoneInfo(zone))


def every(period, change_at="06:00", **options):
    return Config(art={"change_every": period, "change_at": change_at}, **options)


def pieces(library, image_bytes, count=4):
    return [library.add(image_bytes, title=f"Piece {index}", source_id=str(index)) for index in range(count)]


def test_once_a_day_is_the_default_and_keeps_the_day_key():
    cfg = Config(art={"change_at": "05:00"})
    assert cfg.art.change_every == "day"
    for text in ("2026-10-26T04:59", "2026-10-26T05:00", "2026-10-26T23:59"):
        assert art_period(cfg, at(text)) == art_day(cfg, at(text))


def test_the_default_is_not_saved_so_an_older_art_frames_reads_the_settings():
    assert "change_every" not in Config().model_dump()["art"]
    assert every("3h").model_dump()["art"]["change_every"] == "3h"
    assert Config.model_validate(every("3h").model_dump()).art.change_every == "3h"


@pytest.mark.parametrize("value", ["2h", "", "24h"])
def test_other_periods_are_refused(value):
    with pytest.raises(ValueError):
        every(value)


@pytest.mark.parametrize(("period", "now", "key"), [
    ("3h", "2026-10-26T06:00", "2026-10-26T06:00"),
    ("3h", "2026-10-26T08:59", "2026-10-26T06:00"),
    ("3h", "2026-10-26T09:00", "2026-10-26T09:00"),
    ("3h", "2026-10-26T12:00", "2026-10-26T12:00"),
    ("3h", "2026-10-26T05:59", "2026-10-26T03:00"),
    ("1h", "2026-10-26T14:30", "2026-10-26T14:00"),
    ("6h", "2026-10-26T23:59", "2026-10-26T18:00"),
    ("6h", "2026-10-27T00:00", "2026-10-27T00:00"),
])
def test_periods_are_aligned_on_the_start_time(period, now, key):
    assert art_period(every(period), at(now)) == key


def test_a_period_runs_past_midnight():
    cfg = every("3h", "06:30")
    assert art_period(cfg, at("2026-10-26T21:30")) == "2026-10-26T21:30"
    assert art_period(cfg, at("2026-10-27T00:29")) == "2026-10-26T21:30"
    assert art_period(cfg, at("2026-10-27T00:30")) == "2026-10-27T00:30"


@pytest.mark.parametrize(("day", "period", "expected"), [
    # Spring forward: 02:00 does not exist.
    ("2026-03-29", "1h", ["00:00", "01:00", "03:00", "04:00"]),
    ("2026-03-29", "3h", ["00:00", "03:00"]),
    # Fall back: 02:00 happens twice and stays one period.
    ("2026-10-25", "1h", ["00:00", "01:00", "02:00", "03:00", "04:00"]),
    ("2026-10-25", "3h", ["00:00", "03:00"]),
])
def test_a_clock_change_keeps_the_local_alignment(day, period, expected):
    zone = ZoneInfo("Europe/Paris")
    moment = at(f"{day}T00:00", "Europe/Paris").astimezone(UTC)
    keys = []
    while moment.astimezone(zone).hour < 5:
        key = art_period(every(period, "00:00"), moment.astimezone(zone))
        if not keys or keys[-1] != key:
            keys.append(key)
        moment += timedelta(minutes=15)
    assert keys == [f"{day}T{clock}" for clock in expected]


@pytest.mark.parametrize("order", ["shuffle", "sequential"])
def test_the_piece_changes_with_the_period_in_every_order(library, image_bytes, order):
    ids = pieces(library, image_bytes)
    cfg = every("3h")
    cfg.art.order = order
    chosen = []
    for hour in (6, 9, 12, 15):
        first = artwork.todays(cfg, library, at(f"2026-10-26T{hour:02}:00"))["id"]
        assert artwork.todays(cfg, library, at(f"2026-10-26T{hour + 2:02}:59"))["id"] == first
        chosen.append(first)
    assert sorted(chosen) == sorted(ids)  # every piece once before a repeat
    if order == "sequential":
        assert chosen == [row["id"] for row in sorted(library.all(), key=lambda row: (row["created_at"], row["id"]))]


def test_a_layout_that_asks_for_artwork_follows_the_same_period(library, image_bytes):
    """The morning dashboard takes the artwork as its background from the snapshot."""
    pieces(library, image_bytes)
    cfg = every("1h", site={"providers": ["art"]})

    def title(text):
        return json.loads(snapshot(cfg, library, at(text))[SNAPSHOT_PATH][1])["art"]["title"]
    first = title("2026-10-26T06:00")
    assert title("2026-10-26T06:59") == first
    assert title("2026-10-26T07:00") != first


class Frame:
    """A TV that stores uploads and deletes them the way Television does."""

    def __init__(self):
        self.stored, self.sent = [], 0

    def status(self):
        return {"awake": True, "playing": False, "paired": True, "known": True}

    def publish(self, image, owned_ids, record_upload, keep=()):
        self.sent += 1
        content_id = f"art-{self.sent}"
        self.stored.append(content_id)
        record_upload(content_id)
        owned = list(dict.fromkeys([*owned_ids, content_id]))
        return content_id, Television._delete_old(self, owned, content_id, keep), True

    def delete_list(self, ids):
        self.stored = [item for item in self.stored if item not in ids]
        return True


def test_a_day_of_hourly_changes_leaves_one_image_on_the_tv(three_apps, configs, library, image_bytes):  # noqa: F811
    pieces(library, image_bytes)
    # Each piece has its own framing color, so each change really sends new bytes.
    for index, row in enumerate(library.all()):
        library.update(row["id"], selected=True, fit="contain", x=0.5, y=0.5, mat_width=0.05,
                       mat_color=f"#{index * 40:02x}2020")
    configs.save(every("1h", tv={"ip": "192.168.1.50"}))
    frame = Frame()
    controller = Controller(configs, library, tv_factory=lambda _: frame)
    for hour in range(24):
        controller.tick(at("2026-10-26T00:05") + timedelta(hours=hour))
        assert len(frame.stored) == 1, frame.stored
    assert frame.sent == 24


def card(client, headers=None):
    text = client.get("/household", headers={**auth(), **(headers or {})}).text
    return html.unescape(re.search(r'<section class="card settings-panel" id="artwork".*?</section>', text, re.S).group(0))


def save(client, headers=None, **fields):
    data = {"csrf": csrf(client), "enabled": "on", "order": "shuffle", "change_at": "04:00", **fields}
    return client.post("/household/artwork", headers={**auth(), **(headers or {})}, data=data, follow_redirects=True)


def test_the_card_offers_the_four_periods_and_saves_the_choice(tmp_path):
    app = create_app(tmp_path / "data", password=PASSWORD, testing=True)
    client = app.test_client()
    options = re.findall(r'<option value="(\w+)" ?(selected)?>([^<]+)</option>',
                         re.search(r'<select name="change_every">.*?</select>', card(client), re.S).group(0))
    assert options == [("1h", "", "Every hour"), ("3h", "", "Every 3 hours"), ("6h", "", "Every 6 hours"),
                       ("day", "selected", "Once a day")]
    response = save(client, change_every="3h")
    assert app.extensions["configs"].load().art.change_every == "3h"
    assert re.search(r"Saved\. The next artwork comes at (1|4|7|10):00 (AM|PM)\.", response.text)
    assert 'value="3h" selected' in card(client)
    save(client)  # a page drawn before this setting existed keeps the saved choice
    assert app.extensions["configs"].load().art.change_every == "3h"
    assert "Saved. The next artwork comes at 4:00 AM." in save(client, change_every="day").text
    assert save(client, change_every="2h").status_code == 400
    assert app.extensions["configs"].load().art.change_every == "day"


def test_the_labels_are_in_french(tmp_path):
    client = create_app(tmp_path / "data", password=PASSWORD, testing=True).test_client()
    text = card(client, FRENCH)
    for label in ("Changement d’œuvre", "Toutes les heures", "Toutes les 3 h", "Toutes les 6 h", "Une fois par jour",
                  "Ordre", "Aléatoire", "Dans l’ordre", "La nouvelle journée commence à"):
        assert label in text
    assert "Enregistré. La prochaine œuvre arrive à 04:00." in html.unescape(save(client, FRENCH).text)
    refused = save(client, FRENCH, change_every="2h").text
    assert "Choisissez à quelle fréquence l’œuvre change." in html.unescape(refused)
