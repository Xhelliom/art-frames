Issue : codé

**Fait** (`art_frames/api_web.py`, `docs/api.md`, `tests/test_api_add.py`)
- L’envoi d’une image accepte un champ facultatif `collection` : le nom de la collection où la ranger, créée au besoin.
- La collection est retrouvée par sa clé, même renommée dans Art Frames, et sans tenir compte des majuscules ni des espaces en trop.
- Renvoyer le même `external_id` ne duplique ni l’œuvre ni le rangement. Si la collection demandée est nouvelle pour l’œuvre, elle y est ajoutée sans quitter les autres.
- Nom de plus de 80 caractères : refus 400 `bad-collection`, avec un message déjà traduit. Une image refusée ne crée pas de collection.
- `docs/api.md` documente le champ, le refus et les règles de renvoi.

**À savoir**
- Une œuvre sortie à la main d’une collection y revient si l’application la renvoie avec ce nom (§6 de l’étude). C’est écrit dans la documentation.
- La réponse ne dit pas dans quelle collection l’œuvre est rangée : la carte ne le demandait pas.
- Aucune page ne montre encore les collections : c’est la carte 4.

**Vérifié**
- `tests/test_api_add.py` : 27 tests passent, dont 4 nouveaux. `ruff` et `translations.py check` passent. La suite complète revient à la CI de la PR.
