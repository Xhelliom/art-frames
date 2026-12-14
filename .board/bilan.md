Issue : codé

Carte « Vignettes de la NGA servies par Art Frames ».

Fait
- Dans Trouver des œuvres, les vignettes NGA viennent de `/discover/thumbnail/nga/<id>` (même taille, !640,640).
  `api.nga.gov` est retiré de la CSP : le navigateur n'y charge plus rien. « Fiche du musée » reste un lien.
- Cache disque sous `nga/thumbs/` du dossier de données, 2000 fichiers au plus (les plus anciens partent).
- Refus, défi ou image illisible : « Aperçu indisponible », l'œuvre reste ajoutable. Rien n'est contourné.
- Écart : les cartes sont dans `discover.html` (inchangé), pas `_works.html`. Ajouts : `_no_preview.html`,
  sa traduction, une phrase dans `SECURITY.md`.

Vrais appels à api.nga.gov (13/12, User-Agent d'Art Frames, sans rien contourner)
- 3 vignettes réelles : 200 `image/jpeg`, aucun défi (`Server: cloudflare`, pas de `cf-mitigated`).
- Identifiant inexistant : 404. L'identifiant tout à zéro renvoie une image « System Health Check ».
- Observé depuis cette machine seulement ; Cloudflare peut répondre autrement ailleurs ou plus tard.

Autres fournisseurs dont le navigateur charge encore les vignettes (non modifiés)
| Fournisseur | Hôte contacté |
|---|---|
| Met | images.metmuseum.org |
| Cleveland | openaccess-cdn.clevelandart.org |
| Rijksmuseum | iiif.micr.io |
| Wikimedia Commons | upload.wikimedia.org, thumb.wikimedia.org |
| NASA | images-assets.nasa.gov |
| Getty | media.getty.edu |
| Unsplash | images.unsplash.com |
| Pexels | images.pexels.com |
| SMK | iip-thumb.smk.dk |
| Biodiversity Heritage Library | www.biodiversitylibrary.org, redirigé vers bhl-open-data.s3.us-east-2.amazonaws.com |
| Europeana | api.europeana.eu |

Seuls l'Art Institute of Chicago (déjà avant) et la NGA passent par Art Frames.

Vérifications
- 80 tests `test_nga.py`, et `test_artic_images`, `test_find_art_gallery` (1 sauté), `test_i18n`, `test_web` : verts.
- `ruff check` vert. Capture de la page avec de vraies vignettes et un cas sans image, publiée sur la carte.
- Suite complète et CI : non lancées, rien n'est poussé.
