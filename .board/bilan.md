Issue : codé

**Fait**
- Planning : un seul bouton « + Ajouter un moment » et un seul formulaire : Œuvres (Ma sélection, chaque playlist,
  « (vide) » signalé), Vues (chaque vue installée), Horaires De / À, puis la phrase « De … à …, la télé montre … .
  Ensuite, retour à … ». Les pastilles et leurs formulaires ont disparu.
- La phrase suit ce qui vient vraiment (autre moment, ou œuvres en continu, à tour de rôle s’il y en a plusieurs),
  dit l’alternance sur un chevauchement et annonce le refus de deux blocs d’œuvres au même moment. Le serveur
  refuse avec le nom et les heures du moment qui gêne, dans le formulaire.
- L’éditeur d’un moment a la même liste, avec Retirer. « Tout ce qui tourne » n’est plus proposé ; un ancien bloc
  sans source se choisit « Œuvres en continu » dans son seul éditeur et reste sans source.
- Les liens « Ajouter au planning » (Vues, réglages du foyer) ouvrent le formulaire avec la vue cochée.
- Moteur et format enregistré inchangés. Captures 390 px et ordinateur sur la carte ; recettes de cette carte et de
  deux autres cartes (pastille Œuvres) écrites.

**Vérifications (sous `unshare`, fichiers touchés ou liés)** : verts, ruff et traductions propres ; essai dans
Chromium avec et sans JavaScript. La suite complète revient à la CI de la PR.

**Choix à connaître**
- Sans JavaScript, la phrase est masquée (elle ne suivrait pas la saisie) ; tout le reste marche.
- Ma sélection est cochée d’avance dans le formulaire d’ajout.
- Glisser une pastille sur la frise n’existe plus (plus de pastilles) ; glisser un bloc marche toujours.
- Les pastilles de couleur des playlists sont toutes à la teinte des œuvres, comme sur la frise (la maquette en
  montre une rose pour « fleurs »).

**Pas dans cette carte**
- `docs/using.md` décrit encore « Everything that plays » et la ligne « On the TV ».
