Issue : codé

Fait (commit c7f3eee) :
- Explorer montre une œuvre dont le seul doute est « content » : liste, filtres, nombres, couvertures, et téléchargement de sa vignette au rythme habituel.
- Rien n’est relu : le catalogue note déjà le doute de chaque œuvre, seule la condition de lecture change (`_shown()` dans art_frames/explorer/catalogue.py).
- Le titre signalé (nudité, violence) suit toujours le filtre du foyer. « 4k », « size », « type » et « license » restent cachés, seuls ou avec « content ».
- `pick()` et `suggestible()` ignorent ces œuvres. `count()` et `facets()` aussi quand on leur passe `described=True` : nombres annoncés pour Découverte et la radio (artwork.py), et liste des musées et thèmes de la page Playlists (web.py).
- La fiche dit « Le musée ne décrit pas ce que montre cette image. » (.po et .mo).
- Les deux commentaires de content.py sont corrigés. docs/using.md et docs/architecture.md à jour.

Vérifié :
- ruff, et 801 tests des modules touchés et voisins (un test de navigateur, optionnel, est sauté). La suite complète est laissée à la CI.
- Dans un vrai navigateur, sur des œuvres d’exemple : la phrase apparaît sur la fiche sans sujet, pas sur l’autre. Deux captures publiées.

Limites :
- Pas essayé sur le vrai catalogue, ni avec un vrai téléchargement ou une vraie télé.
- Les œuvres apparaissent au fur et à mesure que leurs vignettes arrivent, la nuit ou avec « Remplir maintenant » (200 par musée) : pas toutes dès la mise à jour.
- La page Playlists peut donc annoncer moins d’œuvres qu’Explorer pour un même thème : c’est voulu.
- Le filtre lit le titre, pas l’image : un nu au titre neutre et sans sujet se verra dans Explorer.
- Branche ni poussée ni mise en PR.
