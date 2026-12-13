Issue : codé

**Fait** (commit a5ef449), dans `art_frames/api_web.py` :
- `GET /api/v1/artworks?kind=selection|discovery` (`selection` par défaut ; autre valeur : 400 `bad-kind`).
- `POST /api/v1/artworks/<id>/keep` et `/hide`, avec `Library.keep` et `Library.reject`, comme « Garder » et
  « Ne plus montrer » de la galerie web. `docs/api.md` à jour.

**Changement de comportement** : sans `kind`, la liste ne contient plus les découvertes, seulement Ma sélection.

**À savoir** : `hide` sur une œuvre de Ma sélection répond 404 `unknown-artwork` et ne l'efface pas. Un `cursor`
qui désigne une œuvre effacée répond 400 `bad-cursor` : le client repart de la première page.

**Vérifications** : test_api_read 28 passés ; test_library, test_api_add, test_discoveries, test_device_tokens
84 passés ; ruff vert. Suite complète laissée à la CI. Aucun essai avec Cimaise.

**Recette** : aucune, rien de visible à l'écran tant que Cimaise n'a pas sa rangée Découvertes (carte C3).
