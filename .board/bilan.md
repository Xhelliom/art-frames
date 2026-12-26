Issue : codé

**Fait**
- Planning, carte « À heures fixes » : une seule frise. Les œuvres en continu couvrent la journée et sont nommées
  (« En continu : … », « Page personnalisée » pour un site perso), les blocs sont posés par-dessus, sur deux rangs
  ou plus quand ils se chevauchent. Les lignes par vue et « Sur le téléviseur » ont disparu.
- Sous la frise, la liste des moments par heure : couleur, nom, horaires, « en ce moment » (pas pendant un choix à
  la main), « En alternance avec … », « (non installé) ». Un appui ouvre l’éditeur, sans JavaScript aussi.
- Un bloc Œuvres sans source se lit « Œuvres en continu » (frise et liste).
- Sur ordinateur : déplacer un bloc, ses deux bords et glisser une pastille sur la frise marchent (essayé dans
  Chromium).
- « Allumer la télé » (avec les heures du capteur) et « Partir d’un modèle » en lignes sous la carte. L’épingle
  d’allumage et son trait ont disparu : l’heure se change par la ligne, plus en la faisant glisser.
- 360 px : rien ne déborde ; captures 360, 390 et ordinateur, clair et sombre, publiées sur la carte.
- Recettes « à faire » de deux autres cartes réécrites (« Tout ce qui tourne », « Sur le téléviseur »).

**Vérifications (sous `unshare`, fichiers touchés ou liés)** : verts, ruff et traductions propres. La suite
complète revient à la CI de la PR.
- Un test de `tests/test_artwork.py` était déjà rouge depuis 9719e0c (phrase retirée de la page) : mis à jour.

**Pas dans cette carte**
- « + Ajouter un moment » (carte suivante) : les pastilles restent sous la liste en attendant.
- L’éditeur d’un bloc Œuvres sans source propose encore « Tout ce qui tourne » ; docs/using.md n’est pas à jour
  (cartes suivantes).

**Écarts avec la maquette**
- Les blocs gardent leurs heures écrites sur ordinateur ; repères toutes les 3 h sur ordinateur.
