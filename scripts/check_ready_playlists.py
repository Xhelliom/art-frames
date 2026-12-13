"""Ask the museums again about every work the ready-made playlists chose by hand (art_frames/ready_playlists).

    uv run python scripts/check_ready_playlists.py [name ...] [--data FOLDER] [--sheets FOLDER]

Each work must still exist, be public domain or CC0, wider than high, in 4K and show neither nudity nor violence.
The size is read from the image an import would get, so every image is downloaded: this takes a while.
The National Gallery of Art has no search API: its index is built in --data when it is not there (195 MB).
--sheets writes one contact sheet per playlist, to judge the pictures by eye.
It exits with 1 when a work fails. A museum that does not answer is reported too.
"""

from __future__ import annotations

import argparse
import io
import sys
import tempfile
import time
from http.client import HTTPException
from pathlib import Path

from PIL import Image, ImageDraw, ImageOps

from art_frames import providers, ready
from art_frames.network import FetchError, fetch

PAUSE = 1.0  # seconds between two works: the museums refuse a burst
RETRIES = (30, 90)  # after "slow down" (403 or 429) or a network that fails
COLUMNS, CELL = 5, (384, 216)


def patiently(call, *args, **kwargs):
    for wait in (*RETRIES, None):
        try:
            return call(*args, **kwargs)
        except (OSError, HTTPException, FetchError) as error:
            refused = isinstance(error, FetchError) and error.status not in (403, 429)
            if refused or wait is None:
                raise
            time.sleep(wait)


def check(source, object_id):
    """(what is wrong, the record, the image): the first is empty for a work that can stay."""
    adapter = providers.ADAPTERS[source]
    record = patiently(adapter.artwork, object_id)
    data = patiently(fetch, record["image"], hosts=adapter.HOSTS)
    with Image.open(io.BytesIO(data)) as image:
        width, height = image.size
        image.draft("RGB", CELL)
        picture = ImageOps.contain(image.convert("RGB"), CELL)
    return ready.problems(record, width, height), {**record, "width": width, "height": height}, picture


def sheet(pictures, path):
    rows = (len(pictures) + COLUMNS - 1) // COLUMNS
    canvas = Image.new("RGB", (COLUMNS * CELL[0], rows * (CELL[1] + 24)), "white")
    draw = ImageDraw.Draw(canvas)
    for number, (label, picture) in enumerate(pictures):
        x, y = number % COLUMNS * CELL[0], number // COLUMNS * (CELL[1] + 24)
        canvas.paste(picture, (x + (CELL[0] - picture.width) // 2, y))
        draw.text((x + 4, y + CELL[1] + 6), label[:62], fill="black")
    canvas.save(path, "JPEG", quality=85)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("names", nargs="*", help="playlists to check, all without any")
    parser.add_argument("--data", type=Path, default=Path(tempfile.gettempdir()) / "art-frames-check")
    parser.add_argument("--sheets", type=Path)
    args = parser.parse_args()
    chosen = [item for item in ready.catalogue() if not args.names or item.key in args.names]
    providers.nga.use(args.data)
    if any(source == "nga" for item in chosen for source, _ in item.works) and not providers.nga.updated_at():
        print("Building the National Gallery of Art index…", flush=True)
        providers.nga.refresh()
    failed = 0
    for item in chosen:
        pictures = []
        for source, object_id in item.works:
            time.sleep(PAUSE)
            try:
                found, record, picture = check(source, object_id)
            except (OSError, HTTPException, ValueError, KeyError) as error:
                found, record, picture = [f"{type(error).__name__}: {error}"], None, None
            if picture:
                pictures.append((f"{source}:{object_id} {record['title']}", picture))
            text = f"{record['title']} ({record['width']}×{record['height']}, {record['license']})" if record else ""
            print(f"{item.key} {source}:{object_id} {'FAIL ' + ', '.join(found) if found else 'ok'} {text}", flush=True)
            failed += bool(found)
        if args.sheets and pictures:
            args.sheets.mkdir(parents=True, exist_ok=True)
            sheet(pictures, args.sheets / f"{item.key}.jpg")
        print(f"{item.key}: {len(item.works)} works checked", flush=True)
    print(f"{failed} work(s) failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
