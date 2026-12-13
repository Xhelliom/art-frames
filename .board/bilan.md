Issue : partiel

# Playlists prêtes à l’emploi

## Fait
- Dix playlists prêtes (`art_frames/ready_playlists/*.toml`) : Noël, les quatre saisons, Marines,
  Fleurs, Paysages de neige, Nuit et clair de lune, Japon (estampes). 21 à 35 œuvres chacune,
  choisies à l’œil sur planches contact (National Gallery, Met, Rijksmuseum, Wikimedia Commons).
- Page Playlists : liste « Playlists prêtes à l’emploi » et bouton « Ajouter » ; la playlist est créée
  avec sa période, ses recherches et ses œuvres (importées en tâche de fond, comme Découvertes).
- Noël mis en évidence du 15 novembre au 6 janvier tant qu’on ne l’a pas.
- Libellés français dans le catalogue `playlists` (`translations.py check` passe).
- Script de recontrôle `scripts/check_ready_playlists.py`, planches contact avec `--sheets`.
- Tests hors réseau : `tests/test_ready_playlists.py` ; ruff vert.

## Pas encore fait
- La vérification en ligne complète n’a pas fini de passer. La première passe a été interrompue par une
  coupure réseau (161 œuvres validées, les autres échecs tous réseau) ; une seconde passe tourne.

## Limites
- « Départements » : les recherches d’Art Frames ne filtrent pas par département ; les définitions
  utilisent mots-clés, artistes, fournisseurs et type d’œuvre.
- Les œuvres choisies sont écartées si elles montrent nudité ou violence, plus strict que le filtre par
  défaut (qui laisse la violence dans les peintures).
- Les œuvres de la National Gallery demandent son index local ; tant qu’il n’est pas téléchargé, leur
  import échoue et il n’y a pas de bouton pour les reprendre.
- Noël (1er déc.–6 janv.) chevauche Automne et Hiver : les deux alternent ces jours-là.
- Pas de capture d’écran de la page : aucun navigateur sur la machine.
