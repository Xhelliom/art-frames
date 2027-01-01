"""Extract, compile and check the translations of the web pages (docs/translating.md).

    uv run python scripts/translations.py update <group>   add new texts to a group's .po file
    uv run python scripts/translations.py compile          write every .mo file
    uv run python scripts/translations.py check            list stale .mo files and untranslated texts

Each group of pages has its own catalog, so two pull requests do not edit the same file.
"""

from __future__ import annotations

import argparse
import json
import sys
import tomllib
from pathlib import Path

from babel.messages.catalog import Catalog
from babel.messages.extract import DEFAULT_KEYWORDS, extract_from_dir
from babel.messages.frontend import parse_mapping_cfg
from babel.messages.mofile import read_mo, write_mo
from babel.messages.pofile import read_po, write_po

from art_frames.layouts import TEXT_CONTEXT, manifest_texts
from art_frames.ready import NAME_CONTEXT

ROOT = Path(__file__).resolve().parents[1]
# Flask-Babel's lazy forms, besides gettext, ngettext, pgettext and _.
KEYWORDS = {**DEFAULT_KEYWORDS, "lazy_gettext": None, "lazy_pgettext": ((1, "c"), 2)}
# app.js marks its texts with t(). Their entries get the context "js", so a page can send only them.
SCRIPT_KEYWORDS = {"t": None}
SCRIPT_CONTEXT = "js"
# The layouts' own texts come from their layout.json, and live in this group's catalog.
LAYOUT_GROUP = "reglages"
LAYOUT_FILES = "art-frames-layouts/layouts/*/layout.json"
# The ready-made playlists' names come from their files.
READY_FILES = "art_frames/ready_playlists/*.toml"


def key(message):
    """What names a catalog entry: its text (the singular one) and its context."""
    text = message.id[0] if isinstance(message.id, (list, tuple)) else message.id
    return text, message.context or ""


def sources(root):
    """Every marked text in the code, as a catalog template."""
    with (root / "babel.cfg").open(encoding="utf-8") as stream:
        method_map, options_map = parse_mapping_cfg(stream)
    template = Catalog(fuzzy=False)
    for pattern, method in method_map:
        script = method == "javascript"
        found = extract_from_dir(root, [(pattern, method)], options_map,
                                 keywords=SCRIPT_KEYWORDS if script else KEYWORDS)
        for filename, _line, message, comments, context in found:
            template.add(message, locations=[(filename, None)], auto_comments=comments,
                         context=SCRIPT_CONTEXT if script else context)
    for path in sorted(root.glob(LAYOUT_FILES)):
        manifest = json.loads(path.read_text(encoding="utf-8"))
        for text in manifest_texts(manifest):
            template.add(text, locations=[(path.relative_to(root).as_posix(), None)],
                         context=TEXT_CONTEXT + manifest["id"])
    for path in sorted(root.glob(READY_FILES)):
        template.add(tomllib.loads(path.read_text(encoding="utf-8"))["name"],
                     locations=[(path.relative_to(root).as_posix(), None)], context=NAME_CONTEXT)
    return template


def catalogs(root, locale="*"):
    return sorted((root / "art_frames" / "translations").glob(f"*/{locale}/LC_MESSAGES/messages.po"))


def load(path):
    with path.open("rb") as stream:
        return read_po(stream, locale=path.parts[-3])


def update(root, group, locale):
    """Write the group's .po: the texts it already has, and the texts no other group has."""
    path = root / "art_frames" / "translations" / group / locale / "LC_MESSAGES" / "messages.po"
    catalog = load(path) if path.exists() else Catalog(locale=locale, project="art-frames", fuzzy=False)
    own = {key(message) for message in catalog if message.id}
    others = {key(message) for other in catalogs(root, locale) if other != path
              for message in load(other) if message.id}
    wanted = Catalog(fuzzy=False)
    wanted.creation_date = catalog.creation_date  # no new date on each run
    for message in sources(root):
        elsewhere = (message.context or "").startswith(TEXT_CONTEXT) and group != LAYOUT_GROUP
        if message.id and (key(message) in own or key(message) not in others and not elsewhere):
            wanted.add(message.id, locations=message.locations, auto_comments=message.auto_comments,
                       context=message.context)
    catalog.update(wanted, update_header_comment=False)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as stream:
        write_po(stream, catalog, width=110, ignore_obsolete=True)
    return path


def compile_all(root):
    """Write the .mo beside each .po. Fuzzy entries stay out, so their texts show in English."""
    for path in catalogs(root):
        with path.with_suffix(".mo").open("wb") as stream:
            write_mo(stream, load(path))


def _texts(catalog):
    """The translated entries: {key: its translations}."""
    found = {}
    for message in catalog:
        strings = tuple(message.string) if isinstance(message.string, (list, tuple)) else (message.string,)
        if message.id and not message.fuzzy and any(strings):
            found[key(message)] = strings
    return found


def stale(root):
    """The .mo files that are missing or do not match their .po."""
    found = []
    for path in catalogs(root):
        compiled = path.with_suffix(".mo")
        if compiled.exists():
            with compiled.open("rb") as stream:
                built = _texts(read_mo(stream))
            if built == _texts(load(path)):
                continue
        found.append(compiled.relative_to(root).as_posix())
    return found


def missing(root, locale):
    """The marked texts with no translation in this language: they show in English."""
    done = {item for path in catalogs(root, locale) for item in _texts(load(path))}
    wanted = {key(message) for message in sources(root) if message.id} - done
    return sorted(f"{text} [{context}]" if context else text for text, context in wanted)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Translations of the Art Frames pages.")
    commands = parser.add_subparsers(dest="command", required=True)
    one = commands.add_parser("update", help="add new texts to a group's .po file")
    one.add_argument("group")
    one.add_argument("--locale", default="fr")
    commands.add_parser("compile", help="write every .mo file")
    check = commands.add_parser("check", help="list stale .mo files and untranslated texts")
    check.add_argument("--locale", default="fr")
    args = parser.parse_args(argv)
    if args.command == "update":
        print(update(ROOT, args.group, args.locale).relative_to(ROOT))
    elif args.command == "compile":
        compile_all(ROOT)
    else:
        old, untranslated = stale(ROOT), missing(ROOT, args.locale)
        for path in old:
            print(f"Compile again: {path}")
        for text in untranslated:
            print(f"No {args.locale} translation: {text}")
        return 1 if old or untranslated else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
