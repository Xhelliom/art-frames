# Audit de clarté : ce qui s'affiche, quand, et où le régler

*22 décembre 2026. Code lu et appli lancée en mode démo (une télé, trois vues factices, données à part), sur `d297f9c`. Captures publiées sur la carte. Le cas à deux télés est lu dans le code, pas essayé ; rien n'a été essayé sur une vraie télé. Aucun code de l'application n'est modifié.*

## En bref

- **« Afficher maintenant » est clair, le bandeau qui suit ne l'est qu'à moitié** : un choix à la main est écrit, mais rien n'écrit qu'on est en automatique.
- **Le Planning ne montre que les vues.** Le reste du temps est un bloc gris « Ce qui tourne », qui renvoie ailleurs et ne dit pas ce qui passe.
- **« Œuvres » mélange le catalogue et la diffusion** (onglet « Ce qui tourne » : interrupteurs et réglage par télé).
- **Le menu met les Vues avant les Œuvres**, mêlées aux réglages sous « Foyer ».
- **Recommandation : retirer l'onglet et mettre toute la diffusion dans le Planning.** D'abord « le reste du temps » (sans toucher au moteur), puis des blocs « Œuvres » avec leur source.

## 1. Points confus, vérifiés dans le code

| # | Ce qu'on voit | Pourquoi |
|---|---|---|
| 1 | **En automatique, « En ce moment » ne dit pas « automatique »** pendant les œuvres : « À l'écran : … · playlist Noël ». À la main s'ajoutent « choisi à la main » et un bouton. L'œuvre choisie n'est pas marquée dans « Afficher maintenant ». | `web.py` `playing_view` : « Automatique » ne s'écrit que faute de toute autre origine. |
| 2 | À la main, quand le choix finit hors créneau (« 1 heure » choisi à 15:21) : « puis **le planning reprend (Œuvres)** ». Les œuvres passent pour un élément du planning, sans dire lesquelles. Avec « jusqu'au prochain créneau » à 17:00, « (News & weather) » est juste. | `web.py` `now_line` (le plan à la fin du choix), `playing_view` |
| 3 | Le même geste a deux noms : « Revenir à l'automatique » (En ce moment), « Reprendre le programme maintenant » (Planning). Le choix à la main s'appelle aussi « maintien ». | `_ui.html` `now_banner`, `web.py` `hold_view` |
| 4 | **Planning : on ne sait pas ce qui passe hors des vues**, ni comment y mettre une playlist. | `day_timeline` : le trou s'appelle « Ce qui tourne », c'est un lien. Un bloc ne porte qu'une vue (`config.Block`). |
| 5 | Pendant Noël, « Ce qui tourne » dit que Ma sélection et Marines **« Jouent »** alors que Noël joue seule. | `playlists.playing` (voulu et documenté dans le code, illisible à l'écran) |
| 6 | Bandeau contradictoire : « playlist Noël, seule » en titre, l'image vient de Ma sélection, et « Rien n'y est encore prêt » en petit. | `playing_view`, `playlist_now` |
| 7 | **Ce qui tourne se règle sur deux pages** : interrupteurs dans « Ce qui tourne » et dans « Playlists », mais celui de Ma sélection seulement dans la première. Nouvelle playlist : deux formulaires différents. | `playing.html`, `playlists.html` |
| 8 | Le réglage « une télé joue autre chose » est par télé, mais rangé dans Œuvres (section Foyer). La page de la télé n'y mène que s'il est déjà réglé. | `playing.html`, `now_banner` |
| 9 | Couper « Tourne sur la télé » sur une œuvre la retire **aussi de toutes les playlists**. L'interrupteur ne le dit pas. | `library._playlist_rows` : `a.selected=1` |
| 10 | Un mot pour plusieurs choses : « Œuvres » est le menu, le mode Art sur le Planning (« En ce moment : Œuvres ») et une entrée de l'onglet « Écran ». | traductions de `Artwork` |
| 11 | Plusieurs mots pour une chose : « Vue » / « Écran » ; « News & weather » (bandeau, Planning) et « Actualités et météo » (Afficher maintenant). | `source_name` sans traduction, `layout_text` avec |
| 12 | **Défaut** : la page Playlists affiche « True œuvre » / « False œuvre » quand la playlist a une seule œuvre. | `web.py` `made_of` : le premier `Counter.update` recopie des booléens. |
| 13 | **Menu : « Vues » et ses trois pages passent avant « Œuvres »**, qui semble alors un réglage des vues. Contenu et réglages sont dans le même groupe « Foyer ». | `_sidebar.html` |

## 2. Choisir ce qui tourne dans le Planning

Chaque bloc « Œuvres » choisit : **tout ce qui tourne** (défaut) · **mes œuvres** · **une playlist**. Le nom est écrit sur le bloc.

**Le moteur sait déjà** : montrer un bloc `artwork` enregistré dans le planning (vérifié avec `apps.plan`) ; montrer les œuvres d'une seule playlist (`artwork_piece(playlist_id=…)`, utilisé par « Afficher maintenant ») ; se replier sur Ma sélection si elle est vide ; faire alterner deux blocs qui se chevauchent.

**Ce qui manque** :
- un champ `source` sur le bloc, écrit seulement s'il est choisi. Une version plus ancienne refuserait le réglage (`extra="forbid"`) : pas de retour en arrière sans l'effacer ;
- porter cette source du plan jusqu'à l'image envoyée, au bandeau et à l'API (la pause à la main le fait, le planning non) ;
- **aller chercher de nouvelles œuvres** pour une playlist citée par un seul bloc : `artwork.prepare` ne sert que ce qui tourne en général. Sans cela elle ne s'enrichit plus ;
- l'écran : on ne peut pas dessiner un bloc Œuvres (`add_block` n'accepte que les vues), un bloc enregistré s'afficherait « (non installé) », et `save_block` perdrait la source. Sans vue installée ou avec un site personnalisé, la frise n'a ni bloc ni ligne « Sur le téléviseur ».

**Priorités proposées** (le plus haut gagne) :
1. Le choix à la main.
2. La vue du planning.
3. Le bloc Œuvres avec une source nommée : passe devant les dates, l'interrupteur et le réglage de la télé.
4. Le reste du temps : réglage de la télé, sinon playlist dans ses dates, sinon ce qui est allumé à tour de rôle.

Playlist vide : mes œuvres, et le bloc le dit. Playlist supprimée : le bloc redevient « tout ce qui tourne ». Deux blocs Œuvres ne se chevauchent pas ; un bloc Œuvres et une vue alternent, comme deux vues.

## 3. Retirer l'onglet « Ce qui tourne »

« Œuvres » garde Vos œuvres, Explorer, Trouver et Playlists (contenu, nom, dates).

| Aujourd'hui dans l'onglet | Demain |
|---|---|
| Interrupteurs (Ma sélection, playlists) | Planning, panneau **« Le reste du temps »** sous la frise, avec les noms et l'état (« Noël joue seule jusqu'au 6 janvier ») |
| Une télé joue autre chose | Le même panneau, sur le Planning de cette télé |
| Rythme et ordre | Restent dans Réglages du foyer, lien depuis le panneau |
| Bandeau « À l'écran » | Déjà sur « En ce moment » |
| Nouvelle playlist | Déjà dans « Playlists » |
| Interrupteurs de la page Playlists | Retirés : une ligne d'état et « Régler dans le Planning » |

- **Une télé** : une liste à cocher, rien d'autre.
- **Deux télés** : la liste est marquée « Toutes les télés » ; dessous, « Cette télé joue autre chose » ouvre sa propre liste.
- **Aucune migration** : le panneau écrit les mêmes réglages (`playlists.switch`, `set_exception`). `/playing` redirige vers le Planning, l'entrée « Œuvres » ouvre « Vos œuvres ».

| Option | Pour | Contre |
|---|---|---|
| **A. Tout dans le Planning (recommandée)** | Une seule page répond à « quoi, quand » | Un réglage du foyer sur la page d'une télé : à écrire en toutes lettres |
| B. Interrupteurs sur Playlists, le Planning ne fait que nommer | Moins de travail | Retombe dans « réglé ici, visible là » (points 4 et 7) |
| C. Dans Réglages du foyer | Portée évidente | Loin du Planning, contraire à la demande |

## 4. Le menu latéral

| Aujourd'hui | Proposé |
|---|---|
| **Télé** : En ce moment, Planning, Affichage, Capteur, Santé, Réglages | **Télé** : inchangé (la diffusion est là) |
| **Foyer** : Vues (+ chaque vue), Œuvres, Réglages du foyer, Serveur | **Contenu** : Œuvres, puis Vues (+ chaque vue) |
| | **Réglages** : Réglages du foyer, Serveur |

**Recommandé** : « ce qu'on montre », « quand » (bloc de la télé) et « comment » sont alors séparés. Œuvres d'abord : c'est ce qui passe par défaut. Rien ne change d'adresse ; les conditions d'affichage des entrées (`uses_artwork`, site personnalisé) restent.

## 5. Depuis `qui-decide-quoi.md`

- La **piste 1** (« Ce qui tourne ») a été réalisée en entier : interrupteurs, dates repliées, réglage par télé, recherches converties, premières œuvres à la création. Se sont ajoutés collections, musées et thèmes, playlists prêtes et « Jouer sur la télé ».
- La **piste 2** (« Quand joue quoi ») avait été écartée : moteur « à beaucoup changer » pour un besoin non exprimé, « à rouvrir si ce besoin vient ». **Il est venu.** Et le moteur sait désormais jouer une seule playlist, ce qui réduit le coût.
- On n'en reprend qu'une partie : **la playlist posée sur un créneau**. Pas de frise de l'année (les dates restent sur la playlist), pas de bascule de tous les réglages par télé.

## 6. Questions pour l'opérateur

Chaque carte prend la réponse entre parenthèses, faute de mieux.

1. Une playlist **éteinte** choisie sur un bloc y joue-t-elle ? (Oui : c'est « Marines le soir seulement ».)
2. En décembre, un bloc « Marines » garde-t-il Marines, ou Noël passe-t-elle devant ? (Il garde Marines.)
3. « Tout ce qui tourne » reste-t-il le mot, une fois l'onglet retiré ? (Oui.)
4. Les dates restent-elles sur la playlist, et non dans le Planning ? (Oui.)
5. L'interrupteur par œuvre : continue-t-il de la retirer aussi des playlists ? (Oui, mais il le dit : « Peut être affichée ».)

## 7. Cartes proposées, dans l'ordre (aucune n'est créée)

Base `homelab`. Libellés français et anglais, tests des fichiers touchés.

1. **Corriger « True œuvre » / « False œuvre » sur la page Playlists**
   Fichiers : `art_frames/web.py` (`made_of`), tests des playlists.
   Critères : avec 0, 1 ou 2 œuvres, chaque partie affiche un nombre.
2. **Menu latéral : Contenu (Œuvres puis Vues), à part des réglages**
   Fichiers : `templates/_sidebar.html`, `translations/`, tests des pages.
   Critères : l'ordre du § 4, sur ordinateur et téléphone ; « Œuvres » précède « Vues » ; aucun lien perdu.
3. **« En ce moment » dit toujours si c'est automatique ou à la main**
   Fichiers : `web.py` (`playing_view`, `hold_view`), `templates/_ui.html`, `schedule.html`, `translations/`.
   Critères : le bandeau commence par « Automatique » ou « Choisi à la main » ; quand le choix finit hors créneau, il annonce le retour aux œuvres et dit lesquelles (playlist ou ma sélection), sans parler du planning ; quand il finit sur un créneau, il nomme la vue ; un seul libellé pour le bouton de retour, sur toutes les pages ; le choix en cours est marqué dans « Afficher maintenant ».
4. **Planning : « Le reste du temps », et retrait de l'onglet « Ce qui tourne »**
   Fichiers : `web.py`, `templates/schedule.html`, `playing.html` (supprimé), `playlists.html`, `_ui.html`, `_sidebar.html`, `household.html`, `docs/using.md`.
   Critères : on coche sur le Planning ce qui tourne ; la playlist en période est nommée et les autres sont dites en attente ; avec deux télés, chacune peut jouer autre chose ; le panneau est là aussi sans vue installée et avec un site personnalisé (l'onglet retiré est le seul à tout réunir) ; aucun réglage perdu ; plus aucun lien vers l'onglet.
5. **Moteur : un bloc Œuvres avec sa source**
   Fichiers : `config.py`, `apps.py`, `controller.py`, `artwork.py`, `site.py`, `playlists.py`, `api_web.py`.
   Critères : les priorités du § 2 ; une playlist citée par un seul bloc reçoit de nouvelles œuvres ; une playlist supprimée est retirée des blocs ; sans source, rien ne change.
6. **Planning : dessiner un bloc Œuvres et lire son nom** (après 4 et 5)
   Fichiers : `web.py` (`day_timeline`, routes des blocs), `templates/schedule.html`, `static/`, `starters.py`, `docs/using.md`.
   Critères : on ajoute, déplace et modifie un bloc « Œuvres » avec ses trois choix ; le nom est écrit sur le bloc et sur la ligne « Sur le téléviseur » ; la ligne « Sur le téléviseur » et les blocs Œuvres existent aussi sans vue installée.
7. **Un mot par chose**
   Fichiers : `web.py` (`source_name`), `templates/_ui.html`, `gallery.html`, `translations/`.
   Critères : « Vue » partout (plus d'« Écran » pour une vue) ; chaque vue a le même nom sur toutes les pages ; l'interrupteur par œuvre dit son effet sur les playlists ; le titre du bandeau ne nomme pas une playlist qui n'a rien montré.
