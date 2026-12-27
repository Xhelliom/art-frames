Issue : codé

Fait (commit f365561) : GET /api/v1/playlists dans art_frames/api_web.py, sa section dans docs/api.md, 6 tests dans
tests/test_api_playlists.py. Les tests API (tests/test_api_*.py) passent : 162. ruff passe sur les fichiers touchés.
La suite complète est laissée à la CI de la PR.

Choix à connaître :
- « allumée » (on) = l'interrupteur du foyer dans « Œuvres en continu » ; les sources propres à une télé ne comptent pas.
- Image de Découverte : la dernière œuvre qu'elle a apportée et qui est encore là, sinon null.
- Image d'une playlist : sa première œuvre, même si la playlist n'est pas encore prête.
- Ma sélection ne figure pas dans la liste (dit dans la doc).

Pas de recette : rien de visible dans Art Frames ; l'écran de Cimaise n'est pas dans cette carte.
