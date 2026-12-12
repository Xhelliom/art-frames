Issue : codé

Carte « Rejouer le banc de recherche après le lot G ».

- Fait : 30 requêtes rejouées une fois en réel sur homelab (4190d63), 6 musées, orientation « Toutes » ; section « Après le lot G » dans docs/recherche.md (avant/après, 5 pires requêtes et causes). Aucun code de produit.
- Résultat : note 0,04 → 1,40, bons 0,2 → 6,5, œuvres en page 1 0,3 → 13,8, requêtes à zéro 23 → 0.
- Limite : le banc a attendu jusqu'à 90 s par source ; l'application n'attend que 6 s (Met et Rijksmuseum souvent plus lents), la page 1 à l'écran peut être plus pauvre.
- Tests : aucun, la carte ne change que la documentation.
- Reste : revue et fusion de la PR vers homelab ; les pistes (dictionnaire anglais, estampes) sont hors carte.
