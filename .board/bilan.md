Issue : codé

Fait (cec46d6) : avec deux télés ou plus, « Ce qui tourne » montre un bloc replié « Une télé joue autre chose » ; chaque télé est « comme tout le foyer » ou joue ce qu’on coche (Ma sélection, playlists). `POST /tv/<tv>/playing`, champ facultatif `daily_sources` (télé principale au niveau haut des réglages), écrit seulement quand il est réglé. La page de la télé dit « réglage de cette télé » avec un lien. Playlist supprimée : retirée des réglages ; liste vide : retour au foyer. Le planning n’est pas touché.

Écart avec la carte : `DisplayConfig.load` ne remplace pas `cfg.art.daily_sources`, il porte la liste de la télé dans `cfg.daily_sources`, que `playlists.sources()` applique. Sinon, les pages du foyer ouvertes avec `?tv=` auraient lu et réécrit la liste d’une télé comme celle du foyer.

Choix faits, à confirmer :
- L’exception gagne sur les dates, et aussi sur l’interrupteur d’une playlist (une playlist éteinte pour le foyer peut jouer dans la chambre).
- Elle s’applique tout de suite, dans les deux sens : l’œuvre déjà tirée pour la période est retirée au sort pour cette télé. L’interrupteur du foyer, lui, attend toujours le changement suivant.
- Avec une seule télé, un réglage resté en place est ignoré.
- Dans la liste du foyer, une playlist jouée par une seule télé reste marquée « Arrêtée ».

Tests : 14 ajoutés (test_playlists, test_tv_model), vus en échec avant. Verts : ces deux fichiers, plus config, displays, library, daily_sources, now_banner, now_page, i18n, i18n_tv, saved_searches, static_hooks, web (226) ; ruff et translations check. Suite complète laissée à la CI.
Captures publiées (données factices, aucune vraie télé essayée). Pas de push ni de PR.
