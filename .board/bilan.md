Issue : codé

Fait : l'onglet « Explorer » de la page Œuvres, lu uniquement dans le catalogue local.
- Par musée, Par catégorie, Collections : tuiles avec image et nombre d'œuvres, puis grille des œuvres.
- Filtres secondaires « Département du musée » et « Époque », dans les trois vues.
- Défilement progressif par 48 œuvres ; sans JavaScript, un lien « Plus d'œuvres ».
- Sur chaque œuvre : Ajouter à Ma sélection, Ajouter à une playlist, Afficher maintenant. Les routes de « Trouver des œuvres » sont réutilisées. La page reste en place et le résultat s'affiche en haut.
- Seuls les musées activés dans le foyer apparaissent, avec ses filtres de contenu. Les textes sont traduits (groupe « explorer »).

Correction après l'échec de la CI (PR du lot, #40) : le test « aucun réseau » comptait les connexions d'une recherche de télé laissée en arrière-plan par un autre test. Reproduit, puis corrigé : seuls les appels des pages comptent. Le test détecte toujours une page qui appellerait le réseau.

Vérifié :
- tests ciblés et ruff ; la suite complète reste à la CI ;
- dans Chromium, ordinateur et téléphone, avec 450 œuvres d'essai : défilement sans doublon, ajout, playlist, échec d'import. Aucune requête extérieure. Cet essai a révélé un bug, corrigé : les boutons restaient bloqués après la première action.

Pas vérifié :
- avec le vrai catalogue, qui n'est pas sur cette machine : les images des captures sont des dessins d'essai ;
- « Afficher maintenant » sur une vraie télé : l'essai va jusqu'au message « Associez votre téléviseur ».

Limites :
- L'onglet reste vide tant que la première nuit de remplissage n'est pas passée ; la page le dit.
- Une collection n'apparaît qu'à partir de 40 œuvres. Les œuvres « à classer » ne sont visibles que par musée ou collection.
- La liste des départements garde les 30 plus grands de chaque musée.
