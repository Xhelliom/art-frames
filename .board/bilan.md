Issue : codé

Commit 0476583, sur la branche board/explorer-un-bouton-remplir-maintenant (non poussé, pas de PR).

Fait
- « Remplir maintenant » sur l'onglet vide et en bas d'Explorer : une série de jour, 200 vignettes par musée.
- Une seule série à la fois, sur le fil du remplissage ; progression affichée et rafraîchie toutes les 5 s.
- Mêmes étapes et même débit que la nuit ; la nuit est inchangée.
- Tests sans réseau ; traductions françaises ; docs/architecture.md.

Vérifications
- test_explorer, test_explorer_page, test_i18n, test_playlist_explorer, test_static_hooks : 132 passent ; ruff propre.
- PyPI ne répondait pas : environnement d'un autre worktree (même uv.lock), avec le code d'ici.
- Rafraîchissement vérifié dans Chromium sur un serveur local. Aucun essai avec les vrais musées.
- Suite complète : laissée à la CI.

À savoir
- La série n'est pas enregistrée : un redémarrage l'arrête, la nuit reprend.
- Elle peut finir sous 200 (musée épuisé, en pause après un refus, dossier plein).
  Si tous les musées sont en pause, un clic s'arrête aussitôt, sans message.
- Au premier remplissage, le Met télécharge d'abord sa liste (340 Mo) : la barre reste immobile un moment.
- Pendant la nuit (1 h - 6 h), le bouton laisse place à « Le remplissage de nuit est en cours. »
- Le texte de l'onglet vide dit toujours « Les premières apparaissent après une nuit » (non modifié).
- En mode démo, pas de bouton.
- Hors liste de la carte : app.js (rafraîchissement) et style.css (barre).
