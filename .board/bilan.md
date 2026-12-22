Issue : codé

**Cause : des dates de fichier identiques.** Le cache de l’agenda garde 8 fichiers et retire les plus
anciens selon leur date de modification (`calendar-storage.mjs`). Des écritures rapprochées peuvent
recevoir la même date (granularité de quelques ms du noyau). Le tri garde alors l’ordre de `readdir`,
donc l’ordre des noms (sha256) : `feed-0` pouvait survivre, et un fichier tout juste écrit pouvait être
supprimé. Ce n’est ni l’horloge du test ni les dates `2026-10-26`.

**Fait** (commit sur la branche de la carte) : chaque sauvegarde pose une date strictement postérieure à
la précédente ; le test fige `Date.now` pour couvrir le cas des sauvegardes au même instant.

**Vérifié**, sur `calendar-sync.test.mjs` seul :
- 20/20 passages verts (5 tests).
- L’échec de la CI ne se reproduit pas tel quel ici (0 sur 100, noyau 6.18). En simulant des dates
  grossières : ancien code 0/20, nouveau code 20/20.

**Pas fait** : rien n’est poussé ; la CI (`ubuntu-22.04`) et la republication des écrans restent à voir sur la PR.
