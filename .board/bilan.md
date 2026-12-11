Issue : partiel

Fait (Trouver des œuvres) : après « Ajouter à Ma sélection » ou l’ajout à une playlist, l’adresse de retour porte les œuvres cochées (`work=source:id`), la page les recoche, donc aussi celles en cours d’import. La confirmation (« N œuvres ajoutées… ») et le bouton « Tout décocher » existaient déjà ; « Tout décocher » retire en plus `work` de l’adresse.
Pas fait : la galerie (Ma sélection). Son ajout à une playlist redirige volontairement vers la page Playlists, donc il n’y a rien à garder coché ; elle n’a pas de bouton « Ajouter à Ma sélection ». Décision de produit à prendre si on veut changer cela.
Tests : 3 ajoutés dans tests/test_find_art_gallery.py (fichier entier vert). Pas de test JS pour le retrait de `work`.
