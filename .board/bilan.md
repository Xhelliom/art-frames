Issue : codé

**Fait**
- Planning : la carte « Œuvres en continu » est la première carte réglable, sous « En ce moment ». Un interrupteur
  par source (sur place, ou formulaire simple sans JavaScript), l'état seulement s'il apporte quelque chose, la ligne
  « Nouvelle œuvre » vers le réglage du rythme, les alertes quand elles s'appliquent, la phrase « vaut pour toutes
  les télés » et « Cette télé joue autre chose ». Ancre `#rest-of-time` gardée.
- « Ce qui change, et quand », la phrase d'ordre de priorité et le délai de redessin ont disparu. L'alternance
  se dit sous la frise, seulement si des blocs se chevauchent.
- Choix à la main : le bandeau nomme ce qui est affiché, jusqu'à quand et ce qui suit.
- Reprise : la frise ne dit plus « Le reste du temps ». Les plages libres disent « En continu : … » avec les sources
  de cette télé, et changent aussi quand on bascule un interrupteur. `.board/bilan.md` avait été supprimé sans
  commit : restauré puis réécrit.

**Vérifications (sous `unshare`, fichiers touchés ou liés seulement)** : verts, ruff propre. La suite complète revient
à la CI de la PR. La mise à jour de la frise sans rechargement a été essayée dans Chromium (pas de test automatique).

**Limites**
- Sur l'onglet d'un autre jour, la frise nomme les sources qui jouent aujourd'hui (les saisons ne sont pas projetées).
- À 390 px, les textes longs de la frise sont coupés ; le texte entier reste dans l'infobulle.

**Pas dans cette carte** : frise unique « À heures fixes », « Ajouter un moment », les autres pages et `docs/using.md`.

**Écarts avec la maquette** : interrupteurs à la couleur du composant existant (pas jaunes) ; lien vers les playlists
en bas de la carte.

**Constaté, non corrigé** : sur une télé sans aucune vue installée, pas de bandeau pendant un choix à la main
(c'était déjà le cas).
