Issue : codé

Commit « feat: API : afficher, garder et prolonger une œuvre d’Explorer », sur la branche de la carte (non poussé).

Fait :
- POST /api/v1/show accepte work (« musée:numéro »), seul parmi artwork, layout, playlist et work. La tâche télécharge l’œuvre, qui devient une découverte. Déjà dans la bibliothèque : reprise telle quelle, sans nouveau téléchargement ni doublon.
- POST /api/v1/explorer/keep : une tâche ajoute l’œuvre à Ma sélection, ou garde la découverte existante. Elle a sa propre file et n’attend pas les commandes de la TV. État final : kept.
- POST /api/v1/radio accepte work ; l’œuvre de départ n’est pas importée, comme sur le site.
- GET /jobs/<id> donne artwork, l’identifiant de l’œuvre, à la fin d’un show avec work ou d’un explorer/keep ; null si le téléchargement a échoué.
- Mêmes contrôles qu’import_artwork() : une œuvre sans description, au titre écarté par hurtful() ou « Ne plus montrer » reste choisissable.
- Échec du musée : museum-failed (réessayer) ou no-image (le musée ne donne pas d’image utilisable), avec un message en français. 404 unknown-work, 503 unreadable-catalogue.
- docs/api.md à jour.

À savoir pour Cimaise :
- Si la TV refuse l’image (veille, programme en cours), l’œuvre téléchargée reste dans les découvertes : la fiche peut la garder, et un nouvel essai ne retélécharge rien. Elle part 30 jours après le téléchargement ; sinon 30 jours après son dernier affichage.
- explorer/keep répond toujours par une tâche, même si l’œuvre est déjà là.
- Une œuvre d’un musée désactivé et absente de la bibliothèque donne unknown-work.

Hors des fichiers de la carte : web.py (5 lignes, pour le motif et le message d’un échec du musée) et le catalogue de traductions « decouvrir » (3 textes).

Vérifié : ruff, traductions, test_api_show et test_api_radio (103 tests), puis test_i18n, test_jobs, test_sources, test_api_explorer, test_api_read, test_unsplash et test_commons (394 tests) : tout passe. TV et musées simulés : pas essayé avec un vrai musée, une vraie TV ni Cimaise. Suite complète laissée à la CI.

Recette : aucune, rien n’est visible tant que la fiche de Cimaise n’utilise pas ces routes. Aucun rendu visuel produit.
