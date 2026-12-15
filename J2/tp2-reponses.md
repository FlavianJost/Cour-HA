# TP2 — Réponses aux questions à consigner

## Mission 1.3 — `two_node: 1`

En bref : `two_node: 1` dit à votequorum que, dans un cluster à deux nœuds, le
nœud resté seul garde le quorum (1 vote sur 2). Nécessaire car il n'y a pas de
fencing et que le survivant doit continuer à servir ; dangereuse car une
coupure du lien réseau donne deux nœuds seuls, donc deux quorums et deux
maîtres (split-brain).

Extrait de `/etc/corosync/corosync.conf` sur n1 (sortie brute :
[tp2-cluster.txt](tp2-cluster.txt)) :

    quorum {
        provider: corosync_votequorum
        two_node: 1
    }

### Ce que fait la directive

Corosync calcule le quorum par vote : normalement, un nœud a le quorum s'il
détient **la majorité** des votes. À deux nœuds (1 vote chacun), la majorité
est 2 sur 2. Un nœud qui perd contact avec l'autre n'a plus qu'1 vote sur 2 :
il perd le quorum.

`two_node: 1` active le cas particulier « cluster à deux nœuds » de
votequorum. Quand un nœud se retrouve **seul** (l'autre est absent ou n'a
jamais rejoint), votequorum lui accorde le quorum avec 1 vote sur 2, et
attend l'arrivée du second (`wait_for_all`) au démarrage. Le survivant reste
donc « partition with quorum » et garde le droit de gérer les ressources.

### Pourquoi elle est nécessaire ici

- Le cluster n'a que deux nœuds et **aucun fencing** (`stonith-enabled=false`) :
  il n'existe ni IPMI, ni PDU pilotable dans VirtualBox (et dans notre lab
  LXC, `pve_guest_power` arrête un conteneur, mais rien n'est branché comme
  agent STONITH). Sans `two_node: 1`, la panne d'un nœud ferait perdre le
  quorum au survivant.
- Avec `no-quorum-policy=ignore`, Pacemaker continuerait à tourner sans
  quorum, mais le cluster ne serait plus « partition with quorum » et les
  opérations d'écriture sur le CIB resteraient bloquées. `two_node: 1` rend
  le scénario « un nœud tombe » utilisable : c'est le cas de la mission 3.3,
  où n1 seul a repris le groupe après l'extinction de n2.

### Pourquoi elle est dangereuse

- **Split-brain.** Si le lien réseau entre n1 et n2 est coupé (et non un
  nœud éteint), **chaque** nœud se croit seul et s'accorde le quorum. Les
  deux peuvent alors lancer la VIP et nginx : deux adresses identiques, deux
  services. Sans fencing, rien ne peut arrêter le nœud « périmé ».
- C'est la cause directe du split-brain étudié au TP5 : la contre-mesure en
  lab est un `qdevice` (témoin externe) qui redonne une majorité réelle.
- La directive suppose **exactement deux membres**. Si l'on ajoute un
  troisième nœud sans retirer `two_node: 1`, le calcul du quorum devient faux.
- Elle masque l'absence de majorité : le cluster ne vérifie plus qu'il a la
  moitié des voix, il décide que « seul = majorité ».

### Verdict pour Oréade

`two_node: 1` + `no-quorum-policy=ignore` + `stonith-enabled=false` est un
réglage de **lab sans fencing**. En production il faut un témoin (qdevice),
du fencing (IPMI/PDU/watchdog) et `stonith-enabled=true` ; alors `two_node`
n'est plus nécessaire.

En production, ce cluster serait considéré comme dangereux car il cumule
`two_node: 1`, `no-quorum-policy=ignore` et `stonith-enabled=false`. Le
premier incident réseau peut conduire à un split-brain. La solution correcte
serait un `qdevice` et un mécanisme de fencing.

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
