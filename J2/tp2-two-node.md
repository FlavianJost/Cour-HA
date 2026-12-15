# TP2 — Explication de `two_node: 1`

Extrait de `/etc/corosync/corosync.conf` sur n1 (sortie brute :
[tp2-cluster.txt](tp2-cluster.txt)) :

    quorum {
        provider: corosync_votequorum
        two_node: 1
    }

## Ce que fait la directive

Corosync calcule le quorum par vote : normalement, un nœud a le quorum s'il
détient **la majorité** des votes. À deux nœuds (1 vote chacun), la majorité
est 2 sur 2. Un nœud qui perd contact avec l'autre n'a plus qu'1 vote sur 2 :
il perd le quorum.

`two_node: 1` active le cas particulier « cluster à deux nœuds » de
votequorum. Quand un nœud se retrouve **seul** (l'autre est absent ou n'a
jamais rejoint), votequorum lui accorde le quorum avec 1 vote sur 2, et
attend l'arrivée du second (`wait_for_all`) au démarrage. Le survivant reste
donc « partition with quorum » et garde le droit de gérer les ressources.

## Pourquoi elle est nécessaire ici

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

## Pourquoi elle est dangereuse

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

## Verdict pour Oréade

`two_node: 1` + `no-quorum-policy=ignore` + `stonith-enabled=false` est un
réglage de **lab sans fencing**. En production il faut un témoin (qdevice),
du fencing (IPMI/PDU/watchdog) et `stonith-enabled=true` ; alors `two_node`
n'est plus nécessaire.

En production, ce cluster serait considéré comme dangereux car il cumule
`two_node: 1`, `no-quorum-policy=ignore` et `stonith-enabled=false`. Le
premier incident réseau peut conduire à un split-brain. La solution correcte
serait un `qdevice` et un mécanisme de fencing.
