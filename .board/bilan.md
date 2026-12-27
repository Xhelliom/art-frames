Issue : codé

Commit « feat: API : les œuvres d’une playlist et l’image entière pour la télécommande », sur la branche de la carte (non poussé).

Fait :
- GET /api/v1/playlists/<id>/artworks?cursor= : les œuvres dans l’ordre de la playlist, 24 par page, même forme que GET /artworks. « discovery » : tout ce que Découverte a trouvé et qui est encore là, œuvres gardées comprises, la dernière d’abord. 404 unknown-playlist, 400 bad-cursor.
- Chaque œuvre porte en plus year, museum et picture_url, partout où l’API en rend une (state, keep et POST /artworks aussi). museum est null pour une image envoyée, importée ou ajoutée par une application.
- GET /api/v1/artworks/<id>/picture.jpg : image entière, 1040 × 780 au plus, jamais agrandie, même cache que tile.jpg.
- docs/api.md décrit les ajouts. Aucun champ existant retiré ni changé.

À savoir :
- Aucune variante existante ne convenait (thumb, display et plain suivent le cadrage) : nouvelle variante « picture », faite depuis l’original au premier appel et effacée avec l’œuvre. Un original déjà assez petit est servi tel quel.
- year est un texte, tel que le musée l’écrit ; il peut être vide.
- Si l’œuvre du curseur est retirée de la playlist pendant le parcours : 400 bad-cursor, reprendre à la première page.
- tests/test_api_radio.py et tests/test_library.py ajustés : ils listaient les champs et les variantes exacts.

Vérifié : ruff, et les tests test_api_playlists, test_api_read, test_api_radio, test_api_add, test_api_show, test_library. Suite complète laissée à la CI. Pas essayé avec la Cimaise installée.

Recette : aucune, rien n’est visible tant que les écrans de Cimaise n’utilisent pas ces routes. Aucun rendu visuel produit.
