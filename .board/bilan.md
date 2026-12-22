Issue : codé

**Cause.** La fixture `started` de `tests/test_open_install.py` appelle le vrai `main()` (5 tests) sans
neutraliser `nga.Refresher.start` ni `Filler.start` (explorateur). Il restait 5 fils de chaque, vivants
jusqu'à la fin de pytest. Au bout de 60 s, les rafraîchisseurs NGA partaient tous ensemble sur le dossier
du test en cours (`nga.use` est global) et se marchaient dessus : `OperationalError`, dont l'avertissement
tombait dans le `caplog` de `test_reliability`. Ils tentaient aussi un vrai téléchargement réseau.

Pourquoi intermittent : « Homelab images » lance la suite en série, « Checks » avec `-n auto` ; le test
n'est touché que si le réveil des fils tombe pendant qu'il tourne.

**Fait.**
- `tests/test_open_install.py` : les deux fils ne démarrent plus (vérifié : 10 fils restants avant, 0 après).
- `tests/test_reliability.py` : l'assertion ne compte que les avertissements du contrôleur.
- `tests/test_reliability.py` passe 20 fois de suite ; `test_open_install.py` 43/43 ; ruff propre.
- L'erreur est reproduite hors pytest (5 `refresh()` en parallèle sur un même dossier, faux fichiers).

**Code applicatif inchangé.** L'application ne démarre qu'un rafraîchisseur par processus : pas de défaut réel.

**Non fait.** Suite complète non lancée (CI de la PR). Rien poussé, pas de PR.
