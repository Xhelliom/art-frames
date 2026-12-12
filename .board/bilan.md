Issue : codé

Fait : `POST /api/v1/artworks` ajoute une image à « Vos œuvres » (onglet Ma sélection), avec le jeton d'accès existant et `Library.add`. Envoi en formulaire `multipart/form-data` : `image`, `title`, `artist` (facultatif), `external_id`.
- Nouvelle image : 201 `added`, avec l'œuvre créée.
- Même `external_id` renvoyé : 200 `exists`, avec l'œuvre déjà là. Deux envois simultanés ne font pas non plus de doublon.
- Refus avec `status` et `message` (en français si la maison est en français) : jeton absent ou faux (401), plus de 25 Mo ou de 40 mégapixels (413), fichier qui n'est pas une image JPEG, PNG ou WebP entière (415), champ vide ou trop long (400).
- `docs/api.md` décrit la route. `docs/hosting.md` renvoie à cette page au lieu de ne citer que `ping`.
- Aucun appel à un service d'IA.

Vérifié : nouveaux tests `tests/test_api_add.py` (23), et les tests jetons, bibliothèque, traductions et lecture de l'API. Essai aussi avec `curl` sur un vrai serveur local. La suite complète est laissée à la CI. Rien n'a été essayé depuis frame-art-catalog ni sur une télé.

À savoir pour frame-art-catalog :
- Un renvoi ne change ni l'image, ni le titre, ni l'artiste : on peut réessayer sans risque. Une image refaite s'envoie sous un autre `external_id`, et donne une deuxième œuvre.
- Les identifiants sont communs à tous les jetons : les préfixer, par exemple `frame-art-catalog:…`.
- Une image déjà ajoutée à la main n'est pas reconnue : elle serait en double.

Pas fait : le champ `collection`. Les collections n'existent pas encore dans le code, seulement dans la proposition `docs/collections.md`. Envoyé aujourd'hui, ce champ est ignoré, et la doc le dit. À ajouter après la carte « Socle » de cette proposition.
