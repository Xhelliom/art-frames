Issue : codé

**Fait** (`explorer/catalogue.py`, `artwork.py`, `library.py`, `web.py`, `displays.py`, `controller.py`, `playlists.html`, `playing.html`, traductions, docs)
- Une playlist peut suivre un ou plusieurs musées et thèmes d’Explorer, sans mot-clé.
- À la création : un choix « Musée ou thème ». Le nom n’est alors pas cherché, sauf si l’on tape aussi des mots-clés.
- Sur une playlist existante : une partie « Musées et thèmes » dans « De quoi elle est faite », avec des cases à cocher.
- À chacun de ses tours, le musée ou le thème apporte une œuvre absente de la bibliothèque, prise au hasard dans le catalogue local.
- Cinq premières œuvres arrivent dès qu’on ajoute un musée ou un thème, comme avec les mots-clés.
- Chaque œuvre dit d’où elle vient (« Tirée de « Rijksmuseum » ») ; « Ce qui tourne » nomme les musées et les thèmes.

**Choix faits**
- Seulement des œuvres en largeur, en 4K, avec les filtres de contenu du foyer : la règle des mots-clés.
- Les œuvres de la playlist, ses mots-clés, ses musées et ses thèmes passent à tour de rôle. Si elle contient des œuvres gardées, un tour leur revient : il n’apporte donc pas de nouveauté.
- Un thème n’est proposé qu’à partir de 40 œuvres en largeur. Les catégories d’Explorer (Portraits, Paysages…) ne sont pas proposées : la carte ne les demandait pas.
- Retirer un musée ou un thème laisse dans la playlist les œuvres déjà arrivées.

**À savoir**
- Il n’y a rien à choisir tant qu’Explorer n’a pas rempli son catalogue, la nuit. La page le dit.
- Musée désactivé ou tout déjà pris : la playlist rejoue ses œuvres, sinon « Ma sélection » passe.
- « Jouer sur la télé » puise dans les œuvres déjà arrivées, sans en apporter de nouvelles, comme avant.

**Vérifié**
- Tests ajoutés dans `tests/test_playlist_explorer.py`. Passent aussi ceux des playlists, collections, sources du jour, découvertes, Explorer, bibliothèque, télés, vocabulaire et traductions, ainsi que `ruff` et `translations.py check`.
- `tests/test_playlist_collections.py` : une attente mise à jour, car une playlist a maintenant quatre parties.
- Parcours dans un navigateur, en français, à 1280 et 390 px, avec un catalogue et des musées d’essai. Captures sur la carte.
- Pas fait : la suite complète (CI de la PR), une vraie télé, de vrais musées.
