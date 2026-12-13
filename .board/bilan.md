Issue : codé

Carte « Art contemporain : ajouter les peintres en CC BY-SA » : CI de la PR #47 réparée et verte (tête 9c49f6f).

Fait
- Seul échec : `tests/test_sources.py` attendait l'ancien ensemble de licences. L'attendu comprend maintenant
  CC BY 3.0 (Guida) et CC BY-SA 3.0 et 4.0, selon la décision de l'opérateur. Cleveland reste hors du 4K.
- Aucun code de production modifié. `pytest tests/test_sources.py` : 57 passent ; CI : les deux « test » passent.
- Poussé sur board/lot-u-remplir-maintenant-et-cc-by-sa-79ce53.

À savoir
- Le détail de la carte (sept peintres, 129 tableaux, écartés, limites) est dans le bilan du commit acc572a.
- Ce bilan n'est commité qu'en local, pour ne pas relancer la CI.
