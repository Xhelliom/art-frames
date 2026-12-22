Issue : codé

Fait : la ligne « Maintenant » / « Ensuite » du Planning nomme la playlist du bloc Œuvres (ou « Ma sélection »),
comme le bloc ; la suite annoncée aussi. Même nom sur En ce moment et l’Accueil (ils lisent `now_line`).
Aucune nouvelle traduction à ajouter. Fichiers de tests liés au Planning passés ; suite complète laissée à la CI.

Non changé :
- Un bloc Œuvres sans playlist (« Tout ce qui tourne ») reste annoncé « Œuvres ».
- Sans mise en page installée, le Planning n’affiche pas la ligne « Maintenant » (comme avant) ; l’Accueil
  peut alors annoncer une suite sans nom à la fin d’un bloc (défaut antérieur, vu à la lecture, non testé).
- Pas de capture d’écran.
