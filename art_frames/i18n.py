"""The language of the web pages: English texts are the gettext keys (docs/translating.md).

Translate when a page is drawn, never what Art Frames stores. Outside a request, such as in background
work, every text stays English.
"""

from __future__ import annotations

from pathlib import Path

from babel.numbers import get_decimal_symbol
from babel.support import Translations
from flask import has_request_context, request
from flask_babel import Babel, get_locale, get_translations

# The languages a page can use. The first one is the language of the source texts.
LANGUAGES = ("en", "fr")
# Each group of pages keeps its own catalog: translations/<group>/<language>/LC_MESSAGES/messages.po.
CATALOGS = Path(__file__).parent / "translations"
# The context that marks a catalog entry as a text of app.js (scripts/translations.py adds it).
SCRIPT_CONTEXT = "js"


def init_app(app, setting):
    """Set up Flask-Babel. setting() is the household's language: "auto" or one of LANGUAGES."""

    def selected():
        if not has_request_context():
            return LANGUAGES[0]
        try:
            language = setting()
        except (ValueError, OSError):  # unreadable settings: an error page must still draw
            language = "auto"
        if language in LANGUAGES:
            return language
        return request.accept_languages.best_match(LANGUAGES, default=LANGUAGES[0])

    app.config["BABEL_TRANSLATION_DIRECTORIES"] = ";".join(
        str(path) for path in sorted(CATALOGS.iterdir()) if path.is_dir())
    Babel(app, locale_selector=selected)
    app.jinja_env.globals.update(current_locale=current_locale, script_catalog=script_catalog)


def household_text(text, language):
    """A text for a picture drawn outside a request, such as the TV's plain frame, in the household's
    language. "auto" has no browser to follow there, so it stays English."""
    if language in LANGUAGES[1:]:
        for path in sorted(CATALOGS.iterdir()):
            if path.is_dir() and (found := Translations.load(str(path), [language]).ugettext(text)) != text:
                return found
    return text


def current_locale():
    """The language of this page, such as "fr"."""
    return str(get_locale() or LANGUAGES[0])


def hour24():
    """Whether this page's language writes times on a 24-hour clock. False outside a request."""
    locale = get_locale()
    return locale is not None and "H" in locale.time_formats["short"].pattern


def decimal(text):
    """A number already written in English, such as "3.1", with this page's decimal sign ("3,1")."""
    return text.replace(".", get_decimal_symbol(current_locale()))


def script_catalog():
    """What app.js needs to write this page's language, or None for English."""
    if current_locale() == LANGUAGES[0]:
        return None
    prefix = SCRIPT_CONTEXT + "\x04"  # how gettext joins a context and a text
    entries = getattr(get_translations(), "_catalog", {})
    messages = {key.removeprefix(prefix): text for key, text in entries.items()
                if isinstance(key, str) and key.startswith(prefix)}
    return {"hour24": hour24(), "messages": messages}
