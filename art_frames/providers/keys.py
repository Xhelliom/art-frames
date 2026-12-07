"""The API keys the household gives to the providers that ask for one.

They live in one private file of the data folder (mode 0600), like the other secrets of the household. A key is
never logged, never put in an address and never written to a page: pages only learn whether one is saved.
"""

from __future__ import annotations

import json
import re
import threading
from pathlib import Path

from ..config import private_write

VALID = re.compile(r"[A-Za-z0-9_\-]{8,128}")

_file: Path | None = None
_lock = threading.Lock()


def use(root: Path):
    """Keep the keys in this data folder."""
    global _file
    _file = Path(root) / "provider-keys.json"


def valid(key: str) -> bool:
    return bool(VALID.fullmatch(key))


def _read() -> dict:
    if _file is None:
        return {}
    try:
        data = json.loads(_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {name: key for name, key in data.items() if isinstance(key, str)} if isinstance(data, dict) else {}


def get(source: str) -> str:
    """The saved key, or "" without one."""
    return _read().get(source, "")


def has(source: str) -> bool:
    return bool(get(source))


def delete(source: str):
    """Forget the key of this provider."""
    if _file is None:
        return
    with _lock:
        data = _read()
        if data.pop(source, None) is not None:
            private_write(_file, json.dumps(data).encode())


def set(source: str, key: str):  # noqa: A001
    key = key.strip()
    if not valid(key):
        raise ValueError("That API key is not valid")
    if _file is None:
        raise ValueError("The key store is not ready")
    with _lock:
        private_write(_file, json.dumps({**_read(), source: key}).encode())
