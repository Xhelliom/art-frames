Issue : codé

PR : https://github.com/Xhelliom/art-frames/pull/53 (base homelab)

Fait : onglet « Vue » au lieu d’« Écran » ; un seul nom de vue, traduit, sur toutes les pages ;
« Tourne sur la télé » dit qu’éteint l’œuvre sort aussi des playlists ; le titre du bandeau ne nomme
plus une playlist qui n’a rien montré (la ligne du dessous la nomme).

Vérifié : tests des fichiers touchés et ruff verts en local ; la CI de la PR passe la suite complète.

Non fait (hors carte) : les autres points du § 1 de l’audit. L’API JSON (liste des vues) garde les
noms anglais des manifestes.
