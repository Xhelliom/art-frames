Issue : codé

**Fait** (`library.py`, `web.py`, `displays.py`, `gallery.html`, `playlists.html`, traductions)
- Table `playlist_collections` et `Library.follow_collections(playlist, collections)`. Les œuvres d’une playlist se lisent à chaque tirage : ajoutées une à une + collections suivies, chacune une fois.
- `Library.playlists()` rend la liste complète dans `works`, et à côté `added` (ajoutées une à une) et `collections` (suivies). Le compteur, « Afficher maintenant », le bandeau et la préparation lisent `works` : `artwork.py` n’a changé que dans un commentaire.
- Supprimer une collection : la confirmation nomme les playlists qui la suivent.
- Page Playlists : pas de bouton « Retirer » sur une œuvre venue seulement d’une collection, il n’aurait rien fait.

**Corrigé en route**
- Avec une deuxième télé choisie, « Vos œuvres » plantait depuis la carte 4 : les collections n’étaient pas partagées entre télés. L’interrupteur d’une playlist et l’import en masse avaient le même défaut, plus ancien.

**Pas fait**
- Aucun écran ne permet encore de suivre une collection : c’est la carte 6. Donc pas de recette sur cette carte.

**À savoir**
- Tirage ordinaire : si Ma sélection dépannait et qu’une première œuvre arrive, le bandeau dit encore « Rien n’est prêt » jusqu’au changement suivant. C’était déjà le cas pour une œuvre ajoutée à la main.

**Vérifié**
- `tests/test_playlist_collections.py` : 24 tests, un ou plusieurs par ligne du tableau du § 3, plus l’exemple suivi, les pages et la deuxième télé.
- Les tests des modules touchés passent, ainsi que `ruff` et `translations.py check`. La suite complète revient à la CI de la PR. Rien n’a été essayé sur une vraie télé.
