Issue : codé

Commit « feat: API : parcourir Explorer par thème, genre, musée et époque », sur la branche de la carte (non poussé).

Fait :
- GET /api/v1/explorer : rangées themes, genres, museums, epochs ; chaque entrée a key, name, count, tile_url (et style pour une époque : « Impressionnisme et Belle Époque », la deuxième ligne de la maquette).
- GET /api/v1/explorer/works : 24 par page, theme, genre, museum et epoch cumulables, total et next_cursor. id et kind sont ceux de l’œuvre déjà dans la bibliothèque, sinon null.
- GET /api/v1/explorer/filters : pour chaque filtre, ses valeurs et leur nombre, plus total, le nombre sans ce filtre, pour la ligne « Toutes ».
- GET /api/v1/explorer/thumbs/<musée>/<numéro>.webp : lue sur le disque, sinon 404 unknown-work. Aucune route n’appelle un musée.
- Filtre de contenu et musées activés comme sur la page Explorer. 400 bad-filter, 400 bad-cursor, 503 unreadable-catalogue.
- explorer_tiles() de web.py est devenu Catalogue.tiles(), dont la page et l’API se servent.
- docs/api.md décrit les quatre routes.

Temps, sur cette machine, copie du vrai catalogue où toute œuvre montrable compte comme ayant sa vignette : 48 590 œuvres montrées. Médiane de 5 appels (maximum) :

| Route | Temps |
| --- | --- |
| /explorer | 370 ms (402) |
| /explorer/works, sans filtre | 95 ms (96) |
| /explorer/works, page vers la 48 000e œuvre | 111 ms (128) |
| /explorer/works?genre=landscapes | 45 ms (47) |
| /explorer/works?theme=winter&epoch=1870-1914 | 28 ms (29) |
| /explorer/filters, sans filtre | 161 ms (178) |
| /explorer/filters, quatre filtres | 124 ms (126) |

Avant l’index, les requêtes seules prenaient environ 1 s pour les rangées et 0,8 s pour la dernière page. L’index work_browsed (3,5 Mo de plus) se crée seul à la première ouverture ; rien à télécharger de nouveau, et la page Explorer en profite. Pas de cache.

À savoir :
- Temps pas mesurés sur le homelab. S’il est plus lent, /explorer est la route à surveiller.
- picture_url est l’image entière si l’œuvre est dans la bibliothèque, sinon la vignette de 400 px : le catalogue n’a rien de plus grand. La fiche de Cimaise sera donc moins nette pour une œuvre pas encore ajoutée.
- Un thème de moins de 40 œuvres n’est proposé ni dans les rangées ni dans les filtres, comme sur la page.
- Les œuvres sans genre (« other ») comptent dans les totaux, mais ne sont pas un genre proposé, comme sur la page.
- labels.py et web.py aussi touchés, pour partager le code.

Vérifié : ruff ; test_api_explorer (nouveau), test_explorer, test_explorer_page, test_playlist_explorer, test_discovery_source, test_api_read : 228 tests passent. Sur le vrai catalogue, l’ancien et le nouveau code rendent les mêmes œuvres, dans le même ordre, et les mêmes nombres. Suite complète laissée à la CI. Pas essayé avec Cimaise.

Recette : aucune, rien n’est visible tant que l’onglet Explorer de Cimaise n’utilise pas ces routes. Aucun rendu visuel produit.
