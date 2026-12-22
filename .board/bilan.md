Issue : codé

PR : https://github.com/Xhelliom/art-frames/pull/55 (base homelab)

Fait : panneau « Le reste du temps » sous la frise (avec ou sans vue installée), état de chaque playlist
(en période nommée, les autres en attente), « Toutes les télés » + « Cette télé joue autre chose » ;
`/playing` redirige ; « Œuvres » ouvre « Vos œuvres » ; page Playlists : ligne d’état + « Régler dans
le Planning ». Mêmes réglages, aucune migration. docs/using.md, docs/configuration.md, français.

Vérifié : tests des fichiers touchés et ruff verts en local ; rendu contrôlé sur captures. La bascule
sans rechargement (app.js) n’a pas été essayée dans un navigateur. La CI de la PR passe la suite complète.

Hors carte, constaté :
- page Playlists : les compteurs affichent « False œuvre » / « True œuvre » avec une seule œuvre
  (web.py, `counts.update` sur un Counter vide, code non touché ici) ;
- sans vue installée ni page « art », le menu n’a pas d’entrée « Œuvres » (comportement antérieur).
