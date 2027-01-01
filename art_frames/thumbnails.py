"""The thumbnails of Find art: this server asks for them and keeps them, so that a browser contacts no museum.

An adapter names the only hosts its thumbnails may come from (THUMB_HOSTS) and the redirects it expects
(THUMB_REDIRECTS, none by default). A refusal, such as an anti-bot check, is never worked around: the pages then show
that there is no preview. All providers share one folder, capped in size; the oldest pictures leave first.
"""

from __future__ import annotations

import hashlib
import http.client
import io
import logging
from pathlib import Path

from PIL import Image

from .config import private_write
from .network import FetchError, fetch

LIMIT = 5_000_000  # of one picture
MAX_PIXELS = 16_000_000  # once decoded
CACHE_BYTES = 200_000_000
TYPES = {"JPEG": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp", "GIF": "image/gif"}

log = logging.getLogger(__name__)


def _mimetype(data):
    """The type of a picture, from its header. KeyError or OSError for anything else."""
    with Image.open(io.BytesIO(data), formats=list(TYPES)) as picture:
        return TYPES[picture.format]


def _check(data):
    """Refuses a page sent instead of the picture, a picture cut short and one too large to decode."""
    with Image.open(io.BytesIO(data), formats=list(TYPES)) as picture:
        if picture.width * picture.height > MAX_PIXELS:
            raise FetchError("The thumbnail is too large")
        picture.load()


class Thumbnails:
    def __init__(self, folder: Path):
        self.folder = folder

    def get(self, url: str, *, hosts: set[str], redirects: int = 0) -> tuple[bytes, str]:
        """The picture at ``url`` and its type, from disk or else from its host. Raises when there is none to show."""
        path = self.folder / hashlib.sha256(url.encode()).hexdigest()
        try:
            data = path.read_bytes()
            return data, _mimetype(data)
        except FileNotFoundError:
            pass
        try:
            data = fetch(url, hosts=hosts, limit=LIMIT, redirects=redirects)
            _check(data)
        except (http.client.HTTPException, SyntaxError, Image.DecompressionBombError) as error:
            raise FetchError("The source sent no picture") from error
        self._keep(path, data)
        return data, _mimetype(data)

    def _keep(self, path, data):
        """Write a picture and drop the oldest over CACHE_BYTES. A full disk only means it is asked again."""
        try:
            private_write(path, data)
            kept = []
            for file in self.folder.iterdir():
                try:
                    stat = file.stat()
                except FileNotFoundError:  # another request has just dropped it
                    continue
                if not file.name.startswith("."):  # a file another request is still writing
                    kept.append((stat.st_mtime, stat.st_size, file))
            total = 0
            for _, size, file in sorted(kept, key=lambda entry: entry[0], reverse=True):
                total += size
                if total > CACHE_BYTES:
                    file.unlink(missing_ok=True)
        except OSError as error:
            log.warning("A thumbnail was not kept (%s)", type(error).__name__)
