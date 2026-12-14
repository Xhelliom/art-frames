Issue : codé

Carte « Toutes les vignettes servies par Art Frames, pas par le navigateur ».

Fait
- Dans Trouver des œuvres, les vignettes de tous les fournisseurs viennent d'Art Frames, sauf Unsplash.
- Un seul mécanisme, `art_frames/thumbnails.py` : chaque fournisseur nomme ses hôtes d'images. Hôte inconnu : 403.
- Aucune redirection suivie, sauf une pour BHL (vers S3). 5 Mo par image ; JPEG, PNG, WebP ou GIF seulement.
- Cache commun `thumbnails/` du dossier de données, 200 Mo au plus. Refus : « Aperçu indisponible ».
- CSP `img-src` : `'self'` et `https://images.unsplash.com`. `SECURITY.md` à jour.

Exception : Unsplash reste en direct
- Ses conditions d'API (§6 et consigne technique 1) exigent le hotlink ; le contourner serait une violation.
- Pexels : aucune règle de hotlink dans la doc d'API ni les conditions du site lues ; il passe par le proxy.
  Les articles d'aide de Pexels n'ont pas été lus. Les crédits affichés ne changent pas.

À savoir
- SMK : `api.smk.dk` coupe la connexion depuis cette machine (rien n'est contourné). Ses vignettes réelles
  n'ont donc pas pu être essayées.
- Le serveur passe de 4 à 8 fils (`__main__.py`) : ils attendent désormais les serveurs d'images.
- Une œuvre sans vignette reste maintenant dans les résultats, avec « Aperçu indisponible » (avant : retirée).
- L'ancien cache `nga/thumbs/` (carte précédente) n'est plus lu ; il peut être supprimé à la main.

Vérifications
- Vrais appels le 14/12, à travers le proxy : Met, Cleveland, Art Institute, Rijksmuseum, Commons, Getty,
  BHL, Europeana et Pexels répondent avec une image. NASA testé par une adresse directe.
- Tests des fichiers touchés : verts, `ruff check` vert. Suite complète et CI : non lancées, rien n'est poussé.
- `test_find_art_gallery` : 21 verts, 1 sauté (test navigateur, activé par `DAYFRAME_TEST_RENDER=1`, que la CI met).
  Activé ici, il ne passe pas le lancement de Chromium (`libglib-2.0.so.0` absente) : la suite du parcours dans
  le navigateur n'est donc pas vérifiée, et aucune capture n'a été faite.
