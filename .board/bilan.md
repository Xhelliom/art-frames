Issue : codé

**Fait**
- « En ce moment » : sous l’image, le titre, l’artiste, l’année et la raison (« Découverte : proche des œuvres de Vincent
  van Gogh que vous avez gardées », ou « proche de « Roses », que vous avez gardée · Fleurs »), puis « Garder » et
  « Ne plus montrer ».
- Garder : l’œuvre entre dans Ma sélection, la page dit « Gardée » avec « Annuler ». Annuler refuse une œuvre ajoutée à la
  main ou rangée depuis dans une collection.
- Ne plus montrer : œuvre supprimée et mise en liste noire, puis une autre de la même source est cherchée (Découverte, ou la
  même recherche de la même playlist) et envoyée tout de suite. Chaque télé qui la montre change aussi.
- Télé éteinte ou en mode TV : ni allumée ni interrompue. L’œuvre suivante est préparée et passe au retour en mode Art.
- Œuvre de Ma sélection : « Dans Ma sélection », sans bouton. Vue à l’écran, ou image mise à la télécommande : rien.
- docs/using.md et traductions à jour. Les filtres sont ceux de l’import existant, inchangés.

**Choix à connaître**
- « Ne plus montrer » agit en un geste, sans confirmation, comme sur la maquette. Il ne s’annule pas.
- « Annuler » est proposé juste après « Garder » ; en revenant plus tard sur la page, l’œuvre se lit « Dans Ma sélection ».
- Si rien d’autre n’est trouvé, Ma sélection passe et le bandeau dit pourquoi.
- Depuis l’onglet Découvertes et l’API, « Ne plus montrer » n’a pas changé : la télé change à son passage suivant
  (30 secondes environ), avec Ma sélection jusqu’au prochain changement.
- Si la télé n’a pas encore reçu l’œuvre de la période en cours (éteinte depuis la veille, par exemple), la page ne
  propose pas les boutons.

**Vérifications (sous `unshare`)** : 17 tests dans tests/test_now_work.py et les fichiers de tests voisins, verts ; ruff et
traductions propres. La suite complète revient à la CI. Captures sur la carte, prises avec une télé simulée : clair, sombre,
sans JavaScript ; aucun débordement à 390, 360, 320 et 1280 px.

**Pas vérifié**
- Rien n’a été essayé sur une vraie télé, ni avec le vrai catalogue ou de vrais musées : le temps réel entre le geste et la
  nouvelle image n’est pas mesuré.
