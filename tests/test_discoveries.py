"""A discovery leaves the TV at the next change, and a purged one never comes back.

The controller, the scheduler, the library and Television's upload and cleanup are the real ones.
Only the Frame is fake: it keeps the images it was sent.
"""

import io
from datetime import UTC, datetime, timedelta

from PIL import Image

from art_frames.config import Config
from art_frames.controller import Controller, art_day
from art_frames.displays import Displays
from art_frames.library import KEEP_DISCOVERY, SHOWN_FORMAT, VARIANTS
from art_frames.television import Television


class Frame:
    """The art channel of a Frame in Art Mode, with the images stored on it."""

    def __init__(self):
        self.stored, self.uploads, self.current = {}, [], None

    def art(self, **_):
        return self

    def rest_device_info(self):
        return {"device": {"PowerState": "on"}}

    def get_artmode(self):
        return "on"

    def upload(self, image, **_):
        self.uploads.append(image)
        content_id = f"upload-{len(self.uploads)}"
        self.stored[content_id] = image
        return content_id

    def select_image(self, content_id, *, show):
        self.current = content_id

    def get_current(self):
        return {"content_id": self.current}

    def delete_list(self, content_ids):
        for content_id in content_ids:
            self.stored.pop(content_id, None)
        return True

    def close(self):
        pass


def picture(color):
    stream = io.BytesIO()
    Image.new("RGB", (600, 400), color).save(stream, "PNG")
    return stream.getvalue()


def setup(configs, library, monkeypatch):
    cfg = Config(site={"providers": ["art"]}, tv={"ip": "192.168.1.50", "mac": "AA:BB:CC:DD:EE:FF"})
    configs.save(cfg)
    frame = Frame()

    def tv(cfg):
        device = Television(cfg.tv, configs.root)
        monkeypatch.setattr(device, "remote", lambda **_: frame)
        monkeypatch.setattr(device, "status", lambda **_: {"awake": True, "playing": False, "paired": True, "known": True})
        monkeypatch.setattr(device, "current_artwork", lambda: frame.current)
        return device

    def capture(cfg, library, now, **_):
        art = library.choose(art_day(cfg, now), cfg.art.order)
        return library.presentation(art["id"])[1]

    controller = Controller(configs, library, tv_factory=tv, capture=capture)
    return Displays(configs, library, controller), controller, frame


def noon(day):
    return datetime(day.year, day.month, day.day, 12, tzinfo=UTC)


def references(library, art_id):
    """Every row of the catalog that still names the artwork."""
    with library.connection() as db:
        return [line for line in db.iterdump() if art_id in line]


def test_a_discovery_leaves_the_tv_at_the_next_change_and_never_returns_after_the_purge(
        configs, library, monkeypatch):
    displays, controller, frame = setup(configs, library, monkeypatch)
    device = configs.load().tv.identity
    # Day J is today: the library records the real time at which a discovery was chosen.
    day_j = noon(datetime.now(UTC))

    found = library.add(picture("#aa3322"), title="Found", source="met", source_id="1",
                        kind="discovery", search_id="search-1")
    library.set_art_turn(art_day(configs.load(), day_j), "search-1", artwork_id=found, done=True)
    assert controller.tick(day_j) == "published"
    found_bytes = library.presentation(found)[1]
    found_upload = frame.current
    assert frame.stored == {found_upload: found_bytes}
    assert library.state("owned_images:" + device) == [found_upload]
    assert library.get(found)["shown_at"]

    mine = library.add(picture("#2255aa"), title="Mine")
    assert controller.tick(day_j + timedelta(days=1)) == "published"
    mine_bytes = library.presentation(mine)[1]
    assert mine_bytes != found_bytes
    # The discovery's upload is gone from the TV, and Art Frames no longer claims it.
    assert frame.stored == {frame.current: mine_bytes}
    assert found_upload not in frame.stored
    assert library.state("owned_images:" + device) == [frame.current]

    # The scheduler purges with the real clock, so move the day it was shown past the delay.
    # Its delivery pass stays on day J+1.
    shown = datetime.strptime(library.get(found)["shown_at"], SHOWN_FORMAT).replace(tzinfo=UTC)
    library.mark_shown(found, shown - KEEP_DISCOVERY - timedelta(minutes=1))
    monkeypatch.setattr(controller, "run_once", lambda: controller.tick(day_j + timedelta(days=1)))
    displays.tick()

    assert [art["id"] for art in library.all()] == [mine]
    assert not any(library.path_for(found, variant).exists() for variant in VARIANTS)
    assert references(library, found) == []

    other = library.add(picture("#33aa55"), title="Mine too")
    for offset in range(1, 7):  # later changes alternate between the two works left
        controller.tick(day_j + KEEP_DISCOVERY + timedelta(days=offset))
    assert {library.presentation(art)[1] for art in (mine, other)} == set(frame.uploads[2:])
    assert found_bytes not in frame.uploads[1:]
    assert found_upload not in frame.stored
    assert found_upload not in library.state("owned_images:" + device, [])
    assert library.state("last_upload")["content_id"] != found_upload
    assert references(library, found) == []
