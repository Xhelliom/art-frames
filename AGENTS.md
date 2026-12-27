# Consignes aux agents

- Commiter dès que le code répond aux critères de la carte, avant tout test long.
- Lancer seulement les tests des fichiers touchés, sous `unshare` :
  `unshare --user --map-current-user --pid --fork --mount-proc --kill-child pytest tests/test_<module>.py -q`
- Ne jamais lancer la suite complète en local : c’est la CI de la PR qui la passe.
- Ne jamais lancer deux fois la même suite en parallèle.
- Ne jamais importer un module de tests dans un autre fichier.
