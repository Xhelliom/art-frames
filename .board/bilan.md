Issue : codé

# Explorer : choisir plusieurs œuvres avec la petite barre

## Fait
- « Choisir » ou appui long : « N choisies », la croix, les cases, la barre Ajouter, Playlist, Ranger, Afficher. Hors de ce mode, ni case ni barre. Retour ferme le panneau puis le mode.
- Panneaux et styles de « Vos œuvres » réutilisés (même code dans `app.js`, `_playlists.html`, `style.css`), avec « Elles rejoignent aussi Ma sélection ». Avec plusieurs télés, « Afficher » demande laquelle.
- Après une action : le choix se ferme, la grille reste en place, l’avancement se lit en bas, « À vous » à la fin. Un échec est dit et l’œuvre reste à ajouter ; file pleine : dit, et le choix reste.
- Une œuvre déjà à vous n’est plus retéléchargée ; si toutes le sont, elle est rangée ou mise en playlist sans tâche de fond (vaut aussi pour Trouver des œuvres).
- Français (.po, .mo), docs/using.md, 3 tests ; captures 390 px claires et sombres et recette sur la carte.

## À savoir
- Sans JavaScript, le bouton « Ajouter à une playlist » d’une carte mène à la même page, œuvre choisie. Le « Afficher maintenant » d’une carte vise la télé courante ; pour une autre, passer par « Choisir ».
- Le bouton « Cocher » de la fiche a disparu (absent de la maquette).
- Changer un filtre pendant un choix recharge la page : le choix est perdu.
- Dans un lot mêlé (à vous et nouvelles) rangé ou mis en playlist, le message final compte aussi les anciennes comme « ajoutées ».
- L’avancement se rafraîchit toutes les 2 s.
- Aucun lien « Trouver des œuvres pour cette collection » n’existe dans le dépôt : rien à vérifier de ce côté.
- Aucune recette d’une autre carte n’a eu besoin d’être réécrite.

## Vérifications
- Sous `unshare` : 247 tests verts (2 ignorés) sur les fichiers touchés et voisins ; ensuite 116 verts avec les nouveaux. test_choose_artworks aussi avec Chromium (6 verts). La suite complète est laissée à la CI.
- Parcours Chromium jetable (360, 390, 1280 px, clair et sombre, sans JavaScript, deux télés, échec, file pleine, Trouver des œuvres) : tout passe. Il n’est pas dans le dépôt.
- Images d’essai ; pas essayé sur un vrai téléphone, ni « Afficher » sur une vraie télé.
- Commits locaux sur la branche ; rien n’est poussé.
