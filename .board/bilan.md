Issue : codé

Fait (commit 533073c) :
- Une seule règle, `hurtful()` dans art_frames/providers/content.py : insulte raciste, esclavage ou ségrégation, dans le titre ou les sujets.
- Elle est lue au moment du choix par Découverte, la radio (Unsplash compris), les musées, thèmes et recherches qui remplissent les playlists, et les chefs-d’œuvre. Elle vaut donc tout de suite pour les fiches déjà au catalogue.
- L’import automatique relit la règle sur la fiche fraîche du musée. Une découverte préparée avant la règle et jamais montrée n’est pas reprise si son titre est en cause.
- Explorer, la recherche et l’ajout à la main ne changent pas. Aucun réglage. docs/using.md et docs/architecture.md à jour.

Vérifié :
- Copie du vrai catalogue du 27/12 : 123 œuvres écartées sur 66 658 (liste publiée : oeuvres-ecartees.md). Les 6 à écarter le sont ; celles à garder passent la règle. Caño Negro n’a pas encore de vignette : elle ne peut pas encore être proposée, pour cette seule raison.
- 1 434 propositions tirées sur ce catalogue depuis 5 œuvres : aucune en cause.
- ruff, et 536 tests des modules touchés et voisins. La suite complète est laissée à la CI.

Choix à connaître :
- Les scènes de « Gypsies » sont gardées, comme demandé. Les harems et odalisques aussi : la carte n’en parle pas.
- Dans le doute, sont aussi écartés : plantations (sauf thé et arbres), émancipation, peintures de castas, cueilleurs de coton, eunuques noirs ou blancs du sultan, « Eskimo », « Jewess », « squaw », « coolie ».

Limites :
- La règle lit les mots, pas l’image : une scène dont ni le titre ni les sujets ne disent rien passe encore.
- Une œuvre déjà montrée, déjà dans une playlist ou déjà prévue pour le prochain changement n’est pas retirée : « Ne plus jamais montrer » la supprime.
- Branche ni poussée ni mise en PR.
