# TP2 — Réponses aux questions à consigner

## Mission 1.3 — `two_node: 1`

Voir [tp2-two-node.md](tp2-two-node.md).

En bref : `two_node: 1` dit à votequorum que, dans un cluster à deux nœuds, le
nœud resté seul garde le quorum (1 vote sur 2). Nécessaire car il n'y a pas de
fencing et que le survivant doit continuer à servir ; dangereuse car une
coupure du lien réseau donne deux nœuds seuls, donc deux quorums et deux
maîtres (split-brain).

## Mission 2.4 — quelle exigence du tableau du TP1 chaque élément satisfait-il ?

Rappel des limites constatées au TP1 (tableau du README TP1, §4) : état
applicatif non répliqué ; pas d'ordre « VIP après service » ; aucune notion
de quorum ; préemption qui fait basculer inutilement ; aucun compteur
d'échec ni politique de re-tentative.

| Élément du TP2 | Exigence du tableau du TP1 satisfaite | Comment |
| --- | --- | --- |
| **Le groupe `oreade_web`** (VIP puis nginx) | **Rien ne garantit l'ordre « VIP après service »** | Le groupe démarre les ressources dans l'ordre de déclaration (`oreade_vip` puis `oreade_nginx`), les arrête en ordre inverse, et les colocalise sur le même nœud. Aucune contrainte explicite n'est écrite : `pcs constraint --full` est vide, c'est le groupe qui porte l'ordre et la colocalisation. |
| **`resource-stickiness=100`** (défaut de toutes les ressources) | **La préemption fait basculer le service inutilement** | Après un déplacement ou un redémarrage, le groupe reste sur le nœud où il tourne : Pacemaker ne le ramène pas sur n1 par « préemption » comme VRRP. Constaté en mission 3.3 : n2 redémarré, le groupe reste sur n1. |
| **`migration-threshold=2`** (sur `oreade_nginx`, avec `failure-timeout=120s`) | **Aucun compteur d'échec, aucune politique de re-tentative** | Pacemaker compte les échecs du moniteur `systemd:nginx` (intervalle 15 s). Au 1ᵉʳ échec, la ressource redémarre sur place (failcount 1). Au 2ᵉ échec dans la fenêtre, le groupe est déplacé vers l'autre nœud (failcount 2). `pcs resource cleanup oreade_nginx` remet le compteur à zéro. |

**Ce qui reste sans réponse** (limites du TP1 non couvertes par ces trois
éléments) : l'état applicatif n'est toujours pas répliqué (pas de stockage
partagé) et le quorum n'existe que par la directive `two_node: 1`, sans
témoin (`qdevice`) ni fencing.

## Mission 3.1 — pourquoi `move-with-constraint` (et `ban`) doit toujours être suivi de `pcs resource clear`

`pcs resource move-with-constraint oreade_web n1` crée une **contrainte de
localisation permanente** `cli-prefer-oreade_web` : n1 est autorisé avec un
score `INFINITY` (`Enabled on: Node n1 (score:INFINITY)`). C'est l'ancien
comportement de `pcs resource move` (et celui de `pcs resource ban`, qui pose
un score `-INFINITY` sur le nœud à exclure).

Depuis pcs 0.11, `pcs resource move` crée une contrainte temporaire
(`cli-prefer-*`) et la supprime automatiquement une fois le groupe déplacé ;
`move-with-constraint` garde l'ancien comportement : **la contrainte reste**.

Ce qui se passe si on oublie `pcs resource clear` :

- le groupe est **épinglé** sur n1 : toute tentative de le replacer ailleurs
  est refusée (score INFINITY) ;
- si n1 tombe, le groupe ne peut pas redémarrer sur n2 (la contrainte
  l'interdit) : le service devient indisponible ;
- les vérifications finales échouent : `pcs constraint --full` garde la
  ligne `cli-prefer-oreade_web`.

Constaté pendant le test : après `pcs resource move-with-constraint`, la
contrainte `cli-prefer-oreade_web` apparaît ; `pcs resource clear oreade_web`
affiche `Removing constraint: cli-prefer-oreade_web` et `pcs constraint
--full` redevient vide (sortie brute : [tp2-move-contrainte.txt](tp2-move-contrainte.txt)).
