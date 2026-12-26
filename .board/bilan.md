Issue : codé

**Fait (le moteur ; les écrans et l’API ont leurs propres cartes)**
- Une radio part d’une œuvre (bibliothèque ou Explorer) et des étiquettes retenues. Elle change toutes les 15 min ou toutes
  les heures, et s’arrête dans 2 h, à minuit ou à la main. La télé revient alors à l’automatique.
- « Suivante » montre une autre œuvre tout de suite ; si aucune n’est prête, elle est cherchée à ce moment-là.
- Deux œuvres d’avance au plus. Celles jamais montrées sont supprimées à la fin, et pourront être retrouvées.
- Elle reprend après un redémarrage, ne concerne qu’une télé, n’en allume aucune et n’interrompt pas un programme.
- Plus rien de proche : la recherche s’élargit, puis la radio s’arrête et « En ce moment » le dit pendant 6 heures.
- En playlist : les œuvres gardées, plus les thèmes, l’artiste ou les sujets retenus, qui continuent de la remplir.
- Le rythme général n’est ni lu ni modifié. Filtres, 4K, paysage, musées, « seen » et liste noire : ceux de Découverte.
- Les pages existantes nomment déjà la radio (« Plus comme « Roses » »).

**Pour les cartes suivantes** : le contrat est dans docs/architecture.md, « The radio "More like this" »
(`radio.tags`, `radio.plan`, `Controller.start_radio`, `next_in_radio`, `radio_playlist`, `resume`).

**Choix à connaître**
- Aucun bouton ne lance encore la radio : rien à essayer à la main, donc pas de recette.
- La radio devenue playlist continue de jouer. Une œuvre gardée ensuite n’y entre que si on redemande la playlist.
- La nouvelle playlist est allumée pour tout le foyer, comme toute playlist créée : elle ne se remplit qu’à ses tours.
- Un arrêt ou une fin se voit à la télé au passage suivant (30 secondes environ).
- « Élargir » peut reprendre une étiquette retirée au départ, avant de renoncer.
- Déjà vrai avant : sans mise en page installée, le Planning n’affiche aucun choix à la main, donc pas la radio non plus.
  À traiter avec les écrans.

**Vérifications (sous `unshare`)** : 28 tests dans tests/test_radio.py, plus les fichiers voisins, verts ; ruff et traductions
propres. La suite complète revient à la CI. Sur un catalogue fabriqué de 28 000 œuvres : 0,8 s pour la première recherche,
0,04 s ensuite, 1 s quand il ne reste rien (sans compter le téléchargement).

**Pas vérifié**
- Rien n’a été essayé sur une vraie télé, ni avec le vrai catalogue ou de vrais musées.
