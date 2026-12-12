Issue : codé

**Fait** (`gallery.html`, `_playlists.html`, `web.py`, `style.css`, traductions, `docs/using.md`)
- Ma sélection : filtres « Toutes N · <collection> N · Sans collection N · + Nouvelle ». Le menu principal ne gagne pas d’onglet.
- Barre des œuvres cochées : « Ranger dans… » à côté de la playlist, avec les collections existantes ou une nouvelle. Les œuvres restent cochées, même depuis « Sans collection » : celles qu’on vient de ranger y restent visibles jusqu’à la visite suivante.
- Collection ouverte : ses œuvres, Renommer, Supprimer (la confirmation dit qu’aucune œuvre n’est supprimée) et « Retirer de <collection> » sur chaque œuvre.
- Chaque œuvre affiche les collections où elle est rangée, comme sur la maquette.

**À savoir**
- « Cocher pour une playlist » devient « Cocher pour ranger ou mettre en playlist ».
- L’ajout et l’import d’images ne se montrent que sous « Toutes » : ils ne rangent pas encore dans une collection (carte 7).
- Les œuvres cochées passent par l’adresse de la page (8 caractères par œuvre). Plusieurs centaines tiennent ; au-delà, un proxy placé devant Art Frames pourrait refuser l’adresse.
- « En faire une playlist » et les playlists qui suivent une collection ne sont pas là : cartes 5 et 6.

**Vérifié**
- 191 tests passent sur les modules touchés, dont 6 nouveaux (`tests/test_collections_page.py`). `ruff` et `translations.py check` passent. La suite complète revient à la CI de la PR.
- Parcours essayé dans Chromium, en mode démo et en français : créer, ranger, retirer, et la confirmation de suppression ouverte. Aucune erreur de console, rien ne dépasse à 390 px. Renommer et supprimer sont vérifiés par les tests.
