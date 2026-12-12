Issue : codé

**Fait** (`web.py`, `playlists.html`, `gallery.html`, `style.css`, traductions, `docs/using.md`)
- Page Playlists, « De quoi elle est faite » : collections suivies, œuvres choisies, mots-clés, chacune avec son nombre d’œuvres. « Choisir les collections » ouvre les cases à cocher, avec leur propre bouton « Enregistrer » : « Modifier » n’y touche pas.
- Chaque œuvre dit d’où elle vient : « Vient de Ma galerie », « Choisie à la main », « Trouvée pour « marine » », ou « Trouvée par une recherche retirée depuis ».
- Une collection ouverte : « En faire une playlist » crée la playlist du même nom, qui la suit, allumée. La ligne « Suivie par… » nomme ses playlists.

**Choix faits**
- Une œuvre choisie à la main **et** présente dans une collection suivie n’a plus de bouton « Retirer » : elle continuerait de passer. Elle affiche ses deux origines. Le bouton revient dès qu’elle quitte la collection. La carte précédente le gardait ; son test est ajusté.
- Appuyer deux fois sur « En faire une playlist » n’en crée pas une deuxième : la première est rallumée.
- Les nombres des trois parties peuvent dépasser le total : une œuvre à deux origines compte dans les deux.

**Limite**
- Une œuvre trouvée par mot-clé, puis gardée, dont la recherche a été retirée, s’affiche « Choisie à la main ».

**Vérifié**
- 5 tests ajoutés dans `tests/test_playlist_collections.py`. Les tests de ce fichier, de la page des collections, des playlists, du vocabulaire et des traductions passent, ainsi que `ruff` et `translations.py check`.
- Parcours réel dans un navigateur, à 1280 et 390 px de large, avec des images d’essai : captures sur la carte.
- Pas fait : la suite complète (CI de la PR) et l’essai sur une vraie télé.
