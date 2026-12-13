Issue : partiel

**Cause** : l'œuvre du jour change à 00:00 UTC (fuseau du test). Lancé entre 22:59 et minuit, le passage simulé
à +1 h 01 tombait le lendemain : l'œuvre du jour n'était plus celle relevée avant la pause.
Preuve CI (PR #32) : les échecs de ce test sont à 23:14-23:15 et 23:54-23:55 UTC (runs 47714087811, 47714083796,
47718003388, 47717997786). Le « ~20:15 » de la carte correspond à la relance (20:06, le 07/12), qui a réussi.

**Fait** : dans ce test seulement, le changement d'œuvre est placé à 12 h de l'heure de lancement ; les assertions
sont inchangées (l'œuvre du jour revient, la pause est levée). `tests/test_api_show.py` : 62 passés, ruff vert.

**Non fait** : la vérification en simulant 23:30 et 20:00 UTC. La commande qui simulait l'horloge a été refusée par
le contrôle de permissions de Claude Code. L'échec n'a donc pas non plus été reproduit en local avant correction.
