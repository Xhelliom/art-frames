Issue : codé

**Fait**
- Source réservée `discovery` (« Découverte »), éteinte par défaut, écrite dans les réglages seulement si on la choisit.
- À son tour, une œuvre nouvelle proche de Ma sélection, préparée à l’avance, rangée dans Découvertes avec sa raison
  (« Proche de « Roses » · Même artiste »). Colonnes `reason` et `close_to` de la table `artwork`, ajoutées seules.
- Effacée 30 jours après son affichage si elle n’est pas gardée ; 30 jours après sa préparation si aucune télé ne l’a montrée.
- Allumée avec Ma sélection, elle alterne. Elle se pose à heures fixes, se choisit par télé et dans « Afficher maintenant »
  (page de la télé, accueil, et `"playlist": "discovery"` dans l’API).
- Ma sélection vide : chefs-d’œuvre du catalogue, et l’écran le dit. Rien à proposer : Ma sélection passe, et l’écran dit
  pourquoi (catalogue vide, rien de proche, musée sans réponse). Nouvel essai au bout de 30 minutes.
- docs/configuration.md dit quoi faire avant de revenir à une version plus ancienne. using, api et architecture à jour.

**Choix à connaître**
- Allumée, elle prend son tour au prochain changement. Pour un moment, un réglage de télé ou un choix à la main, son œuvre
  est cherchée tout de suite et remplace Ma sélection dès qu’elle est prête.
- Avec très peu d’œuvres gardées, la règle de variété du moteur pouvait bloquer Découverte pour toujours : si elle ne
  laisse rien, une œuvre proche vient quand même (peut-être du même artiste que la précédente).

**Vérifications (sous `unshare`)** : 28 tests dans tests/test_discovery_source.py, fichiers touchés verts, ruff et
traductions propres. La suite complète revient à la CI. Neuf captures sur la carte ; aucun débordement à 360 px sur cinq
écrans ; Planning capturé sans JavaScript, en clair et en sombre.

**Pas vérifié**
- Rien n’a été essayé avec le vrai catalogue, de vrais musées ou une vraie télé : œuvres et musées des tests sont simulés.
- Les chefs-d’œuvre ne viennent que du Met et du Rijksmuseum, seuls à les marquer. Sans eux, et Ma sélection vide, la télé
  garde son cadre uni et l’écran le dit.
- La raison se lit dans Découvertes. L’afficher sur « En ce moment » revient à la carte « Garder et Ne plus montrer ».
