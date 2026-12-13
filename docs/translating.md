# Translating the web pages

The pages use gettext through [Flask-Babel](https://python-babel.github.io/flask-babel/). **The English text is the key.** A text without a translation shows in English, so you can translate one page at a time.

The household picks the language on the Household settings page (`language`: `auto`, `en` or `fr`). `auto` follows the browser.

## The one rule

**Translate when a page is drawn, never what Art Frames stores.** Stored texts stay English: activity records, wake results (`analytics.py` finds them by their first words) and plan keys (`window_label`). Saved values stay as they are: translate a choice's label, not its value. Outside a request, such as in background work, every function returns English.

## Mark a text

Keep the English text exactly as it is, and wrap it.

| Where | Write |
| --- | --- |
| Template | `{{ _('Language') }}`, and in a macro call: `settings_card('timezone', _('Timezone'), …)` |
| Template, with a value | `{{ _('Saved %(name)s.', name=name) }}` |
| Template, plural | `{{ ngettext('%(num)s layout', '%(num)s layouts', count) }}` |
| Python | `from flask_babel import gettext as _`, then `_("Saved %(name)s.", name=name)` |
| Python constant, made at import | `lazy_gettext("Monday")`, or `lazy_pgettext("weekday", "Mon")` |
| One English word with two meanings | `pgettext("weekday", "Sun")` |
| `app.js` | `t('All day')`, or `t('{start} to {end}', {start, end})` |

- Mark a whole sentence. Do not join translated pieces: the order of words changes between languages.
- Pass values as `%(name)s`. Do not put an f-string inside `_()`: the script skips it.
- In a template, `_()` always applies `%` formatting, so write a literal percent sign as `%%`.
- A translation goes into the page as is. Use `’` and `« »`, not `"` or `<`.
- `_` is the translation function. Do not use it as a throwaway name in code that translates: ruff reports it in Python, and `{% set _ = … %}` in a template hides it.
- A text of `app.js` and the same text in Python are two entries. The script gives the `app.js` entry the context `js`.
- `t()` has no plural form. Mark two texts and choose one by the count.

Times: use `clock()`, `span_label()` and `day_names()`. They follow the page's language, including the 24-hour clock (`art_frames.i18n.hour24()`). In `app.js`, `i18n.hour24` says the same.

## Where the translations live

Each group of pages keeps its own catalog, so two pull requests do not edit the same file:

```text
art_frames/translations/<group>/fr/LC_MESSAGES/messages.po   the translations you edit
art_frames/translations/<group>/fr/LC_MESSAGES/messages.mo   compiled from it
```

Art Frames loads every group. `socle` holds the translation base: the language card, times and days. Translate each text in one group only.

## Extract, translate, compile

1. Mark the texts.
2. Add them to your group's `.po` file:

   ```sh
   uv run python scripts/translations.py update <group>
   ```

   This adds the marked texts that no other group has, and removes the group's texts that left the code. Where an English text only changed a little, the entry is marked `fuzzy`: check the translation and delete the `#, fuzzy` line.
3. Fill in each `msgstr`. French has three plural forms; give the second and third the same words.
4. Compile, then check:

   ```sh
   uv run python scripts/translations.py compile
   uv run python scripts/translations.py check
   ```

5. Commit the `.po` and the `.mo` files together. Restart Art Frames to load them.

`.mo` files are committed, so a source run, the tests and the Docker image need no build step. A test fails when a `.mo` does not match its `.po`.

## Glossary

One thing has one word, in English and in French.

| English | French | Means |
| --- | --- | --- |
| layout | vue | A layout, such as Weather, News or Morning dashboard: the « Vues » menu, « Aucune vue n’est prévue ». |
| screen | écran | Only the TV’s panel: « Écran noir », « Allumer l’écran ». Never a layout. |
| Your artwork | Vos œuvres | The works saved in Art Frames. |
| museum | musée | Where you search. It has works, never a « collection ». |
| collection | collection | Where you file works of Your artwork, such as « Ma galerie ». It never plays by itself. |
| theme | thème | A ready-made group of museum works in Explore, such as « Les impressionnistes ». |
| playlist | playlist | What plays. It can follow collections, and museums and themes of Explore. |
| Now / Next | En ce moment / Ensuite | The labels of what a TV shows now and later. |
| plan | planning | One day of a TV’s schedule. |
| template | modèle | A ready-made schedule to start from. |
| custom page | page personnalisée | « Website » is only for the advanced settings. |

## Layout texts

A layout's own words (`name`, `description`, `label`, `badge`, `item_label` and its choices) come from its `layout.json`. `update reglages` reads them from `art-frames-layouts/layouts/*/layout.json` into that group's catalog, with the context `layout:<id>`. A page translates them when it draws, with `layout_text(id, text)`; a choice keeps its saved value. A layout the catalogs do not know shows as written.

## Add a language

Add its code to `LANGUAGES` in `art_frames/i18n.py`, to `Config.language` and to the Language card in `household.html`. Then run `update` with `--locale <code>` for each group.
