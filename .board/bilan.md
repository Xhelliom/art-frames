Issue : codé

Carte « Art contemporain : ajouter les peintres en CC BY-SA ».
Commit 11030ea, sur la branche board/art-contemporain-ajouter-les-peintres-en-cc-by-s (non poussé, pas de PR).

Fait
- Sept peintres dans `commons_artists.json`, 129 tableaux choisis un par un : Parameswaran 41, Mironov 22,
  Waser 21, Otdelnov 18, Akindinov 14, Guida 8, Rey 5.
- Chaque fichier doit porter le ticket VRT de Commons ; sans lui il est écarté, même publié par le peintre.
- CC BY-SA et CC BY 3.0 admis pour les seuls artistes qui les portent. Fons Heijnsbroek et David Revoy inchangés.
- Crédit « Peintre · licence du fichier · Wikimedia Commons ». Doc à jour.

Vérifications
- commons (4 fichiers), japanese_prints, content, search, filters : 523 passent ; ruff propre.
- Suite complète : laissée à la CI.
- API réelle : les 129 sortent, avec leur licence ; aucun masqué par le filtre de contenu strict.
- Guida : les 8 fichiers font au moins 3848 px de large (7 lus dans l'en-tête du fichier ; le 8e dépasse
  la limite de pixels de Pillow, donc au-dessus aussi).
- Environnement d'un autre worktree (même uv.lock). Pas d'essai dans l'interface.

À savoir
- `art_frames/providers/base.py` modifié, hors liste de la carte : sans les nouveaux codes de licence,
  le filtre de contenu masquait tout.
- Liste par identifiants (`pages`), sans `account` ni `category` : une recherche par catégorie coûtait un appel
  par peintre (environ 5 s de plus). Un nouveau tableau n'entre donc pas tout seul.
- Écartés au regard : Akindinov « Walk » (nus) et « Patterns of an evening date » (doute), une photo
  d'installation d'Otdelnov, un doublon de Parameswaran. Aussi : 3 fichiers en licence FAL, 2 dessins de Rey.
- Guida : CC BY 3.0 seulement, comme la carte ; ses fichiers en CC BY-SA 3.0 ne sont pas pris.
- La recherche porte sur les noms et catégories Commons (anglais, russe, italien) : « cascade » ne trouve rien.
- Explorer et les playlists prêtes ne listent pas ces tableaux (comme les autres artistes de la liste).
