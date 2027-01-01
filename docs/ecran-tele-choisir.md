# Choisir ce que la télé affiche — étude d'ergonomie

*Étude du 6 décembre 2026. Lecture des gabarits et des routes (`screen.html`, `_ui.html`, `_sidebar.html`, `playlists.html`, `web.py`, `api_web.py`, `rotation.py`, `playlists.py`), et captures de la page en mode démo, en français, avec quatre vues factices. Aucun code de l'application n'est modifié. Rien n'a été essayé sur une vraie télé.*

## En bref

1. **Afficher une œuvre précise est possible, mais caché.** Il faut ouvrir le menu « Afficher maintenant », passer la durée et la liste des vues, puis choisir un titre dans une liste déroulante sans image.
2. **Afficher une playlist maintenant n'existe pas.** Une playlist ne joue que si on la coche dans « Réglages du foyer › Œuvre du jour », pour toutes les télés, et seulement au prochain changement d'œuvre. Ce n'est pas un défaut d'écran : il manque la commande.
3. **Rien ne dit ce qu'on peut mettre en mode Art.** La réponse (une œuvre, une playlist, un écran comme Météo) est éparpillée dans un menu, deux pages et un réglage.
4. **Recommandation : la piste A**, un bloc « Afficher maintenant » à trois onglets sur la page de la télé, sous un bandeau qui dit ce qui joue et jusqu'à quand. On y ajoute le bouton « Jouer sur la télé » de la piste C sur chaque playlist.
5. **Cinq cartes d'implémentation** sont déposées, non démarrées. Cinq décisions de goût restent à prendre (fin du document).

## 1. Ce que l'habitant voit aujourd'hui

Captures publiées sur la carte : `actuel-page-tele.png`, `actuel-menu-afficher.png`, `actuel-menu-afficher-mobile.png`.

![Le menu « Afficher maintenant » ouvert, en démo](images/ecran-tele/actuel-menu-afficher.png)

**La page « En ce moment »** (`/tv/<tv>`, `screen.html`) :

- En tête : le nom de la télé et une phrase d'état (« Mode Art · vérifié il y a 1 minute »). Trois boutons : « Vérifier », « Afficher maintenant ▾ », « ⋯ » (Allumer, Aperçu d'abord…).
- À gauche : l'image envoyée à la télé, son titre, et « Passe à X dans 12 min » quand des vues alternent.
- À droite, une colonne de lignes : Sur le téléviseur, Pièce, Pourquoi, Playlist, Suivant, Santé, Heure d'allumage.
- Un bandeau « X reste affiché jusqu'à… — Reprendre le planning » apparaît seulement quand on a choisi quelque chose à la main.

**Le menu « Afficher maintenant »** (`show_now` dans `_ui.html`), dans cet ordre :

1. « Pendant combien de temps ? » : trois choix.
2. « Choisissez une vue » : Artwork, Weather, Morning dashboard…
3. « Choisissez une œuvre » : une liste déroulante de titres, puis « Afficher cette œuvre ».
4. « Aperçu d'abord… ».

**Le menu de navigation** (`_sidebar.html`) : sous le nom de la télé, six entrées (En ce moment, Planning, Réglages d'affichage, Capteur, Santé, Réglages du téléviseur). Aucune ne sert à choisir quoi afficher. Les œuvres et les playlists sont plus bas, sous « Foyer › Œuvres ».

### Ce qui est confus

| # | Constat | Où |
|---|---|---|
| 1 | La **durée vient avant le choix**. On doit répondre à « pendant combien de temps ? » avant de savoir quoi afficher. | `_ui.html`, `show_now` |
| 2 | L'**œuvre est une liste de titres sans image**, tout en bas du menu. Elle contient toute la bibliothèque (`library.all()`), découvertes comprises. | `_ui.html` l. 154-156, `show_menu` dans `web.py` |
| 3 | **Aucune playlist** dans le menu, ni de bouton « Jouer » sur la page Playlists. Celle-ci renvoie vers une case à cocher dans les réglages du foyer. | `playlists.html`, `household.html` |
| 4 | **Sans vue installée, le menu disparaît** (`show_menu` renvoie `None`). On ne peut alors afficher une œuvre que depuis « Œuvres ». | `web.py`, `show_menu` |
| 5 | **Trois mots pour la même chose** : « vue » (menu), « Vues » (navigation), « layout » dans les noms anglais des vues. Et « Mode Art » en tête désigne l'état de la télé, pas ce qu'on peut y mettre. | gabarits |
| 6 | **« Artwork » reste en anglais** dans le menu et sur le bouton « Afficher Artwork maintenant » : ces deux endroits lisent `app.name` au lieu de `source_name()`, qui traduit. | `_ui.html` l. 152-153, `screen.html` l. 34 |
| 7 | **« Ce qui joue et jusqu'à quand » est réparti en cinq endroits** : phrase d'en-tête, légende de l'image, bandeau de pause, lignes « Pourquoi » et « Playlist ». | `screen.html` |
| 8 | **Revenir à l'automatique** s'appelle « Reprendre le planning » (« Reprendre le programme maintenant » pour une œuvre choisie) et n'existe que dans le bandeau de pause. Le mot « automatique » n'apparaît nulle part. | `hold_banner` |
| 9 | Sur téléphone, le menu ouvert est plus large que l'écran dans la capture. **À vérifier sur un vrai téléphone** : la capture force le menu ouvert sans le script de la page. | `actuel-menu-afficher-mobile.png` |

## 2. Les parcours voulus

| Parcours | Aujourd'hui | Voulu |
|---|---|---|
| **Afficher une œuvre précise** | 4 gestes dans le menu (ouvrir, dérouler la liste, choisir un titre, « Afficher cette œuvre »), sans image. Ou 2 gestes depuis « Œuvres », loin de la page de la télé. | Toucher une vignette sur la page de la télé. |
| **Afficher une playlist maintenant** | Impossible. Détour : cocher la playlist pour tout le foyer et attendre le prochain changement d'œuvre. | Toucher une playlist : une de ses œuvres s'affiche tout de suite, sur cette télé seulement. |
| **Afficher un écran (Météo…)** | 2 gestes dans le menu. C'est le parcours qui marche. | Inchangé, dans le même bloc que les œuvres et les playlists. |
| **Revenir à l'automatique** | Bouton « Reprendre le planning » du bandeau, s'il y a une pause. | Un bouton « Revenir à l'automatique » à côté de ce qui joue. |
| **Voir ce qui joue et jusqu'à quand** | À reconstituer à partir de cinq endroits. | Une ligne : quoi, pourquoi (choisi à la main ou automatique), jusqu'à quand, et ce qui suit. |

## 3. Trois pistes

Maquettes publiées sur la carte, en image et en page HTML statique.

### Piste A — un bloc « Afficher maintenant » sur la page de la télé

![Piste A](images/ecran-tele/piste-a-bloc-sur-la-page.png)

- Un **bandeau d'état** en tête : « À l'écran : « Impression, soleil levant » · choisie à la main · jusqu'à 22:09, puis le planning reprend ». Le bouton « Revenir à l'automatique » n'apparaît que s'il y a quelque chose à annuler.
- Un **bloc à trois onglets** : Œuvre (vignettes et filtre), Playlist, Écran. Toucher une vignette l'envoie sur la télé.
- La **durée** est sous le bloc, déjà réglée sur « jusqu'au prochain créneau ».
- Le menu déroulant disparaît de cette page.

### Piste B — une entrée « Choisir l'affichage » dans le menu de la télé

![Piste B](images/ecran-tele/piste-b-entree-dans-le-menu.png)

- Le choix a **sa propre page**, ouverte depuis le menu de la télé ou depuis un bouton de « En ce moment ».
- Playlists, œuvres et écrans s'y suivent, sans onglets.
- « En ce moment » reste une page d'état, avec le même bandeau.

### Piste C — garder le menu, le compléter

![Piste C](images/ecran-tele/piste-c-menu-complete-et-boutons.png)

- Le menu « Afficher maintenant » est **remis dans l'ordre** (quoi d'abord, la durée ensuite) et gagne les playlists.
- Chaque playlist reçoit un bouton **« Jouer sur la télé »** sur la page Playlists.
- La page ne change pas.

### Comparaison

| | A — bloc sur la page | B — page dans le menu | C — menu complété |
|---|---|---|---|
| Gestes pour afficher une œuvre | 1 | 2 | 3 |
| Montre ce qu'on peut mettre en mode Art | Oui, par les onglets | Oui, sur une autre page | Seulement menu ouvert |
| Vignettes | Oui | Oui, avec le plus de place | Non |
| Ce qui joue reste visible pendant le choix | Oui | Non | En partie (le menu le couvre) |
| Sur téléphone | Le bloc passe sous l'image | L'entrée est dans un menu replié | Le menu s'allonge encore |
| Travail | Le plus long | Moyen | Le plus court |

## 4. Recommandation : la piste A, avec le bouton « Jouer » de la piste C

**Pourquoi A.**

- Le retour de l'opérateur porte sur la page de la télé. C'est là qu'on arrive, c'est donc là que le choix doit se faire, sans menu à ouvrir.
- Les onglets répondent à la question « que peut-on mettre en mode Art ? » sans texte d'aide : une œuvre, une playlist, un écran.
- Une œuvre se choisit à l'image, pas au titre.
- On garde sous les yeux ce qui joue pendant qu'on choisit. La piste B fait quitter cette vue.
- La piste C est la moins chère, mais elle garde le menu, qui est la cause du retour.

**Ce qu'on prend à C.** Le bouton « Jouer sur la télé » sur chaque playlist : il sert la même commande et met le geste à côté de la chose, comme « Afficher sur la TV » sous chaque œuvre.

**Le coût réel n'est pas l'écran.** Dans les trois pistes, il faut d'abord créer la commande « jouer cette playlist maintenant ». C'est la première carte.

### Ce qui existe déjà et se réutilise

| Besoin | Existe | Où |
|---|---|---|
| Afficher une œuvre maintenant, avec durée | Oui | `POST /screen/show-artwork` (`show_artwork` dans `web.py`), `api_web.queue_artwork`, `Controller.show_artwork`, `Hold(art_id=…)` dans `rotation.py` |
| Afficher un écran maintenant | Oui | `POST /screen/show-app`, `Controller.show_app` |
| Durées (prochain créneau, 1 heure, jusqu'à reprise) | Oui | `api_web.HOLDS`, `api_web.hold_end` |
| Basculer la télé en mode Art sur demande | Oui | `artMode` de `POST /api/v1/show` ; « Afficher sur la TV » le fait déjà (`queue_artwork(…, True)`) |
| Revenir à l'automatique | Oui | `POST /screen/resume`, `POST /api/v1/resume`, `Controller.resume` |
| Dire quelle playlist joue et jusqu'à quand | Oui, pour le mode automatique | `playlist_now` dans `web.py` |
| Dire ce qui est en pause et jusqu'à quand | Oui | `hold_view`, `hold_banner` |
| Vignettes des œuvres | Oui | `artwork_image` (variante `thumb`), `gallery-grid` |
| Choisir la télé quand il y en a plusieurs | Oui | `tv_select` dans `_ui.html` |
| Suivi de la commande (file, « En attente… ») | Oui | `display_operation`, `jobs.py` |
| **Jouer une playlist maintenant** | **Non** | Une playlist ne passe que par `cfg.art.daily_sources` ou sa période (`playlists.sources`, `playlists.of_day`). `Hold` ne connaît qu'une vue ou une œuvre. |
| **Vignette d'un écran (Météo…)** | **Non** de façon sûre | `sent_image` ne garde que la dernière image envoyée d'une vue. Les tuiles de l'onglet Écran auront un nom et une icône ; l'image si elle existe. |

## 5. Cartes d'implémentation

Déposées dans la phase « Pilotage depuis la TV », non démarrées, à faire dans cet ordre (chacune dépend de la précédente, car elles touchent les mêmes fichiers).

1. **Jouer une playlist maintenant sur une télé** — la commande : moteur, route web, API.
2. **Dire en une ligne ce qui joue et jusqu'à quand, avec « Revenir à l'automatique »** — le bandeau d'état.
3. **Bloc « Afficher maintenant » à onglets sur la page de la télé** — Œuvre, Playlist, Écran ; remplace le menu sur cette page.
4. **Bouton « Jouer sur la télé » sur chaque playlist** — page Playlists.
5. **Ranger le reste de la page de la télé sous le bloc** — Santé, Pièce, Allumage ; menu de l'accueil aligné.

## 6. Questions pour l'opérateur (décisions de goût, non tranchées)

1. **Rythme d'une playlist lancée à la main.** Elle change d'œuvre au rythme réglé pour l'œuvre du jour (une fois par jour, ou toutes les N heures), ou plus vite (par exemple toutes les 30 minutes) puisqu'on l'a demandée ? Les cartes prennent le rythme réglé, faute de réponse.
2. **Durée par défaut.** « Jusqu'au prochain créneau » comme aujourd'hui, ou « jusqu'à ce que je reprenne » pour une playlist, qu'on lance plutôt pour la soirée ou la saison ?
3. **Les mots.** « Écran », « Vue » ou « Disposition » pour Météo, Matin… ? Et « Revenir à l'automatique » ou « Reprendre le planning » ? Les maquettes écrivent « Écran » et « automatique ».
4. **Place du bloc.** À droite de l'image (maquette), ou au-dessus d'elle pour qu'il soit la première chose vue sur téléphone ?
5. **Quelles œuvres dans l'onglet Œuvre.** « Ma sélection » seulement, ou aussi les découvertes non gardées ?
