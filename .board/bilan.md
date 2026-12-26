Issue : codé

**Fait**
- `art_frames/similar.py` : `labels(art, catalogue)` lit la fiche du catalogue, sinon titre, artiste et année (titres
  français compris). `near(library, catalogue, musées, start=…)` part d’une œuvre ou de toutes celles gardées ;
  `reason_text()` met la raison en mots.
- Sujets, genre et époque d’abord ; même artiste en plus. Noms rapprochés malgré nationalité, dates et ordre ;
  Unknown, Anonymous, « American 19th Century », « after… » ne comptent pas.
- Peinture vers peinture, photo vers photo. Les musées qui ont une œuvre proche ont la même chance : Commons ne noie rien.
- Une œuvre sur cinq est un pas de côté, dit dans la raison. Jamais deux fois de suite le même artiste, ni la même
  œuvre de départ s’il y en a une autre. `after` garde cette variété d’un appel à l’autre.
- « Ne plus montrer » retient les étiquettes (colonne `labels` de `blacklist`, ajoutée seule aux bases existantes).
- Français dans translations/decouvrir (.po et .mo).

**Vérifications (sous `unshare`)** : 308 tests verts sur 11 fichiers, ruff propre. La suite complète revient à la CI.
Sur 30 000 œuvres (les vraies, recopiées) : 1,4 s quand le catalogue a changé, moins de 0,1 s ensuite.
Essai sur la carte : essai-oeuvres-proches.png et .html.

**Limites**
- L’essai n’utilise pas le catalogue de l’app déployée, absent d’ici, mais environ 4 300 œuvres lues ce jour chez la
  NGA, le Rijksmuseum et Commons. Le Met manque : le téléchargement de sa liste a été refusé (« image host is not
  approved »), sans doute une redirection. À vérifier dans l’app, hors de cette carte.
- La recherche Unsplash n’est testée qu’avec un faux Unsplash : pas de clé ici. La photo Unsplash de l’essai est fictive.
- Une œuvre absente du catalogue dont rien ne dit si c’est une photo est prise pour une peinture, sauf si son artiste
  est surtout connu pour des photos.
- Une image sans titre parlant, ni artiste, ni année (« IMG 2034 ») ne donne rien.
- Les œuvres écartées avant cette version n’ont pas d’étiquettes.
- Rien à l’écran : pas de recette.
