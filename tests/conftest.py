import hashlib
import io
import sqlite3

import pytest
from PIL import Image

from art_frames.config import ConfigStore
from art_frames.library import Library


@pytest.fixture(autouse=True)
def no_action_wait(monkeypatch):
    """Tests that hold the TV lock expect "busy" at once, not after the button wait."""
    monkeypatch.setattr("art_frames.controller.ACTION_WAIT", 0)
    # Tests run queued commands in the request thread, so a held lock must not block them for minutes.
    monkeypatch.setattr("art_frames.jobs.JOB_WAIT", 0)


@pytest.fixture(autouse=True)
def no_disk_flush(monkeypatch):
    """Tests never lose power: skip the disk flush (fsync) of every file write, about a fifth of adding a piece.

    test_reliability still proves that writes ask for a flush: it counts the calls to os.fsync."""
    monkeypatch.setattr("os.fsync", lambda fd: None)


@pytest.fixture(autouse=True)
def no_sqlite_flush(monkeypatch):
    """Same reason as no_disk_flush: SQLite waits for the disk at every commit (24 ms each, in a 4K-heavy suite)."""
    real_connect = sqlite3.connect

    def connect(*args, **kwargs):
        db = real_connect(*args, **kwargs)
        db.execute("PRAGMA synchronous=OFF")
        return db
    monkeypatch.setattr(sqlite3, "connect", connect)


_RENDERS: dict = {}  # per process: the two stored pictures of a framing already computed


@pytest.fixture(autouse=True)
def remembered_renders(monkeypatch):
    """Library._render turns a picture into two JPEGs (4K and 800 px), about 0.3 s, and many tests add dozens of
    identical test pictures. The result only depends on the picture and the framing, so compute it once per process
    and write the same bytes again: every file, state and call stays what the real code does."""
    from art_frames.library import Library, private_write
    real = Library._render

    def render(self, art_id, image, fit, x, y, zoom=1.0, mat_width=0.0, mat_color="#e9e2d7"):
        key = (image.size, hashlib.sha256(image.tobytes()).digest(), fit, x, y, zoom, mat_width, mat_color)
        if key not in _RENDERS:
            real(self, art_id, image, fit, x, y, zoom, mat_width, mat_color)
            _RENDERS[key] = {variant: self.path_for(art_id, variant).read_bytes() for variant in ("display", "thumb")}
            return
        self.set_state("rendered:" + art_id, [fit, x, y, zoom])  # as in the real _render
        self.path_for(art_id, "tile").unlink(missing_ok=True)
        for variant, data in _RENDERS[key].items():
            private_write(self.path_for(art_id, variant), data)
    monkeypatch.setattr(Library, "_render", render)


@pytest.fixture(autouse=True)
def no_key_check(monkeypatch):
    """Saving an API key asks the provider once: tests never reach the network, the provider is "down"."""
    from art_frames.network import FetchError

    def down(*args, **kwargs):
        raise FetchError("offline")
    for name in ("unsplash", "pexels"):
        monkeypatch.setattr(f"art_frames.providers.{name}.get_json", down)


@pytest.fixture
def library(tmp_path):
    return Library(tmp_path)


@pytest.fixture
def configs(tmp_path):
    return ConfigStore(tmp_path)


@pytest.fixture
def image_bytes():
    stream = io.BytesIO()
    Image.new("RGB", (600, 400), "#668877").save(stream, "PNG")
    return stream.getvalue()


# Serial for pytest-xdist (-n auto): tests/test_app_install.py only, via xdist_group("serial") and --dist loadgroup.
# Why the other files are not: the tests that send signals (test_app_install,
# test_ops, test_remote, test_layout_install...) signal $PPID or a child they started, never another worker's
# process, every file lives under the test's own tmp_path, and no test binds a fixed port. Three full parallel
# runs in a row gave the same result, with no test flaky.
