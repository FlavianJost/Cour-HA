# Bonus avancé 1 : Split-brain

> **Niveau de criticité : critique**
> **Impact : corruption possible des données**

Preuves brutes : [preuves-bonus.txt](preuves-bonus.txt) (sorties complètes,
15 décembre 2026, horodatages UTC).

Ce test vérifie sur la production le risque annoncé dans
[tp2-reponses.md](tp2-reponses.md) : `two_node: 1` + `no-quorum-policy=ignore`
+ `stonith-enabled=false`.

## Protocole

1. État de départ : groupe `oreade_web` sur **n2**, VIP sur n2 seulement.
2. Coupure du lien Corosync entre n1 et n2, sans arrêter aucun nœud : règles
   `nft` bloquant l'UDP 5405 (port de knet) en entrée et en sortie sur chaque
   nœud :

       nft add table inet split
       nft 'add chain inet split input  { type filter hook input  priority 0; policy accept; }'
       nft 'add rule  inet split input  udp dport 5405 drop'
       nft 'add chain inet split output { type filter hook output priority 0; policy accept; }'
       nft 'add rule  inet split output udp dport 5405 drop'

3. Attente de 15 s, puis relevé sur les deux nœuds : `pcs status`,
   `pcs status corosync`, `corosync-cfgtool -s`, `ip -4 addr show eth0 |
   grep 10.0.10.240` ; six `curl` sur la VIP depuis `adm`.
4. Rétablissement : `nft delete table inet split` sur n1 et n2, puis relevé
   après 25 s.

## Ce qui est observé pendant la coupure

| Élément | n1 | n2 |
| --- | --- | --- |
| `pcs status` — nœuds | `Online: [ n1 ]`, `OFFLINE: [ n2 ]` | `Online: [ n2 ]`, `OFFLINE: [ n1 ]` |
| Quorum | `partition with quorum` | `partition with quorum` |
| `pcs status corosync` | `1  n1 (local)` | `2  n2 (local)` |
| `corosync-cfgtool -s` | `nodeid: 2: disconnected` | `nodeid: 1: disconnected` |
| Groupe `oreade_web` | `oreade_vip` Started **n1**, `oreade_nginx` Started **n1** | `oreade_vip` Started **n2**, `oreade_nginx` Started **n2** |
| VIP `10.0.10.240/24` | **présente** (`inet 10.0.10.240 ... secondary eth0`) | **présente** (`inet 10.0.10.240 ... secondary eth0`) |

Les six `curl` lancés depuis `adm` pendant la coupure ont tous répondu
`Servi par : n1` : `adm` gardait n1 dans sa table ARP. La VIP était pourtant
portée par **les deux** nœuds (ligne `ip addr` ci-dessus).

## Lecture : le scénario redouté

- **n1 pense être seul** (`Online: [ n1 ]`) et, grâce à `two_node: 1`, reste
  `partition with quorum` avec 1 vote sur 2. Pacemaker y démarre donc le
  groupe complet, alors que le groupe était sur n2 avant la coupure.
- **n2 pense être seul** (`Online: [ n2 ]`) et reste aussi
  `partition with quorum`. Le groupe y tournait déjà : Pacemaker ne l'arrête
  pas (`no-quorum-policy=ignore`, et n2 se croit quorataire).
- Résultat : **deux maîtres**, deux nginx actifs, deux fois la même adresse
  10.0.10.240 sur le même réseau. C'est le split-brain.
- `stonith-enabled=false` : aucun des deux nœuds ne peut éteindre l'autre.
  Rien n'arrête le nœud « périmé » ; n1 et n2 peuvent écrire ou servir en
  même temps.

      two_node: 1  +  stonith-enabled=false  +  no-quorum-policy=ignore
                            =  split-brain réel

## Retour à la normale

Après `nft delete table inet split` et 25 s :

- `Online: [ n1 n2 ]`, `partition with quorum` ;
- groupe `oreade_web` : `Started n1` (les deux ressources) ;
- VIP sur n1 seule ; n2 : `VIP absente`, `nginx` `inactive` ;
- `pcs resource failcount show` : `No failcounts` ;
- contrainte `location-oreade_web-n1-50` toujours présente.

Le groupe est resté sur n1 après la fusion : les deux nœuds avaient les
ressources en cours, la préférence `prefers n1=50` (bonus) a départagé en
faveur de n1 ; n2 a arrêté ses copies.

## Contre-mesures (pour la production)

1. Un témoin externe (**qdevice**) qui donne une vraie majorité : un nœud seul
   n'a plus le quorum.
2. Un **fencing** (STONITH) actif : le survivant éteint le nœud douteux avant
   de reprendre le service (voir bonus avancé 2 ci-dessous).
3. Retirer `two_node: 1` et `no-quorum-policy=ignore` dès qu'il y a un témoin.

## Réserves

- Test réalisé **une seule fois** ; les cinq `curl` venaient de la table ARP de
  `adm`, pas d'un équilibrage.
- Pendant la coupure, les deux nœuds portaient la même IP : aucune capture de
  trafic n'a été faite, seules les sorties `ip addr` et `pcs status` font foi.
- Les règles `nft` ont été supprimées ; la table `inet split` n'existe plus
  (`nft list tables` → `table inet filter` seulement).
- La perte de la VIP pour les clients n'a pas été mesurée pendant ce test.

# Bonus avancé 2 : Fencing

Preuves brutes des simulations : section 5 de
[preuves-bonus.txt](preuves-bonus.txt).

## Le concept

**STONITH** = *Shoot The Other Node In The Head*. Le fencing consiste à
**forcer l'extinction** (ou le redémarrage) d'un nœud devenu douteux, avant de
redémarrer ses ressources sur l'autre nœud.

| | Sans fencing (`stonith-enabled=false`) | Avec fencing (`stonith-enabled=true`) |
| --- | --- | --- |
| Ce que Pacemaker sait | « n1 ne répond plus » | « n1 ne répond plus » |
| Ce que Pacemaker ne sait pas | n1 est-il mort, ou juste coupé du réseau ? Tourne-t-il encore ? | — |
| Action avant reprise | on redémarre le service sur n2 **sans être sûr** que n1 est arrêté | ordre de fencing à l'alimentation (IPMI, PDU, fence_pve) : **extinction forcée** de n1, preuve de mort, puis reprise sur n2 |
| Risque | deux nœuds servent en même temps (split-brain, cas du bonus 1) | un seul nœud peut servir à la fois |

Sans fencing, je ne sais pas si le nœud est mort, je le suppose. Avec
fencing, je force son extinction et je le sais.

## Schémas

Quorum avec témoin (`qdevice`) — la contre-mesure au split-brain :

    n1
     \
      qdevice        (témoin externe : 1 vote)
     /
    n2

Chaque nœud a 1 vote ; avec le `qdevice`, la majorité est de 2 votes sur 3.
Un nœud isolé (1 vote) n'a plus le quorum.

Chaîne de fencing :

    Pacemaker
        ↓
    STONITH
        ↓
    IPMI
        ↓
    Power OFF

## Chaîne de production

    Production (Pacemaker sur n2)
       │ constate la perte de n1 (token Corosync perdu)
       ▼
    STONITH : dispositif de fencing (IPMI/iDRAC/iLO, PDU pilotable,
             fence_pve via l'API Proxmox…)
       │ ordre « reboot » ou « power off »
       ▼
    Alimentation / carte IPMI du serveur n1
       │ extinction forcée (aucun service ne peut plus écrire ni répondre)
       ▼
    Pacemaker démarre oreade_vip puis oreade_nginx sur n2

Variante : **watchdog Linux** (SBD + watchdog matériel ou `softdog`). Chaque
nœud nourrit le chien de garde ; s'il ne le fait plus (blocage, perte du
cluster), le chien de garde redémarre la machine tout seul. Dans notre CIB :
`have-watchdog: false` (aucun watchdog actif).

## État dans le lab

- `stonith-enabled=false` (choix pédagogique du sujet, sans IPMI ni PDU).
- Aucun dispositif de fencing configuré.
- Paquet `fence-agents 4.12.1` installé sur n1 et n2 : `fence_dummy`,
  `fence_pve`, `fence_mpath` existent ; `fence_dummy` sert aux tests.
- Dans Proxmox, l'équivalent manuel d'une extinction forcée est
  `pve_guest_power stop` (utilisé en mission 3.3 pour « poweroff » n2).

## Simulation (sans toucher à la production)

Trois copies du CIB exporté (`cibadmin -Q > /tmp/cib-production.xml`) et
`crm_simulate -x <copie> -f n1 -S` (perte brutale de n1, nœud actif) :

| Cas | CIB simulé | `Transition Summary` |
| --- | --- | --- |
| **A. Sans fencing (production)** | `stonith-enabled=false` | `Start oreade_vip ( n2 )`, `Start oreade_nginx ( n2 )` — reprise immédiate, sans s'assurer que n1 est éteint |
| **B. Stonith activé, aucun dispositif** | `stonith-enabled=true`, aucun agent | **vide** — `Node n1: UNCLEAN (offline)`, ressources toujours `Started n1 (UNCLEAN)` : le cluster refuse de reprendre tant que le nœud n'est pas fence |
| **C. Stonith activé + `fence_dummy`** | `stonith-enabled=true`, `stonith_n1` et `stonith_n2` (`stonith:fence_dummy`, `pcmk_host_list`) | `Fence (reboot) n1 'peer is no longer part of the cluster'`, puis `Move oreade_vip ( n1 -> n2 )`, `Move oreade_nginx ( n1 -> n2 )`, `Start stonith_n1/n2 ( n2 )` |

La production n'a pas changé : après les simulations, `pcs property config`
donne toujours `stonith-enabled: false` et `no-quorum-policy: ignore`, le
groupe est toujours sur n1.

## Ce qu'il faudrait pour un fencing réel en production

1. Un chemin d'alimentation pilotable par nœud : IPMI/iDRAC/iLO, PDU
   pilotable, ou l'API Proxmox (`fence_pve`).
2. Déclarer un dispositif STONITH par nœud (`pcs stonith create …`),
   `stonith-enabled=true`, et tester son fonctionnement (`pcs stonith
   fence`).
3. Un témoin de quorum (`qdevice`) pour ne plus dépendre de `two_node: 1`.
4. Un watchdog (SBD) pour que le nœud se redémarre seul s'il perd le cluster.

## Réserves

- Le fencing n'est **pas actif** sur le cluster : seul `crm_simulate` a été
  utilisé sur des copies du CIB, aucun agent `fence_dummy` n'a été créé en
  production.
- `fence_dummy` un agent de test : il ne coupe aucune alimentation réelle.
- Aucun test de `pcs stonith fence` réel n'a été fait (pas d'IPMI/PDU dans le
  lab).

# Bonus avancé 3 : Simulations avancées

Preuves brutes : [preuves-bonus.txt](preuves-bonus.txt)
(sorties complètes de `crm_simulate`, 15 décembre 2026).

## Méthode

1. Export du CIB de production (sans le modifier) :

       cibadmin -Q > /tmp/cib-production.xml      # 96 lignes

   État exporté : groupe `oreade_web` sur **n1**, `Online: [ n1 n2 ]`,
   contrainte `location-oreade_web-n1-50` (`prefers n1=50`).
2. Chaque scénario est simulé avec `crm_simulate -x <fichier> -S`, qui lit le
   CIB depuis le fichier (pas le CIB vivant), calcule la transition et
   l'affiche (`Transition Summary`, `Executing Cluster Transition`). Aucun
   ordre n'est envoyé au cluster (`pcs property config` et `pcs status`
   vérifiés inchangés en fin de série).
3. Deux façons d'injecter un événement :
   - `-d <nœud>` / `-f <nœud>` : nœud qui tombe (`-d` down, `-f` fail) ;
   - `--op-inject <ressource>_<tâche>_<intervalle>@<nœud>=<code>` : résultat
     d'une opération (ici un `monitor` qui retourne `7` = « not running »).

## Résultats

| Scénario | Commande | `Transition Summary` |
| --- | --- | --- |
| **Perte de n1** (nœud actif) | `crm_simulate -x /tmp/cib-production.xml -d n1 -S` | `Start oreade_vip ( n2 )`, `Start oreade_nginx ( n2 )` ; après : `Online: [ n2 ]`, `OFFLINE: [ n1 ]`, les deux resources `Started n2` |
| **Perte de n2** (nœud inactif) | `crm_simulate -x /tmp/cib-production.xml -d n2 -S` | **vide** — rien à déplacer, le groupe est déjà sur n1 |
| **Perte de nginx — 1ᵉʳ échec** (moniteur 15 s) | `--op-inject oreade_nginx_monitor_15000@n1=7` | `Recover oreade_nginx ( n1 )` — redémarrage sur place, fail-count incrémenté (`fail-count-oreade_nginx#monitor_15000++`) |
| **Perte de nginx — 2ᵉ échec** (CIB intermédiaire) | `--op-inject oreade_nginx_monitor_15000@n1=7` sur `/tmp/cib-nginx-fail1.xml` | `Move oreade_vip ( n1 -> n2 )`, `Recover oreade_nginx ( n1 -> n2 )` — `migration-threshold=2` atteint, le groupe part sur n2 |
| **Perte de la VIP** (moniteur 10 s) | `--op-inject oreade_vip_monitor_10000@n1=7` | `Recover oreade_vip ( n1 )`, puis `Restart oreade_nginx ( n1 ) due to required oreade_vip start` |

## Ce que ces transitions montrent

- **Pacemaker raisonne en événements et en scores.** Une opération de
  surveillance en échec incrémente un compteur (`fail-count`). Avec un seul
  échec, la ressource est **récupérée sur place** (`Recover`). Au deuxième
  échec dans la fenêtre `failure-timeout=120s`, `migration-threshold=2`
  produit un **déplacement** du groupe (`Move`, `Recover n1 -> n2`).
- **Le groupe porte l'ordre et la colocalisation.** Quand la VIP tombe,
  `oreade_nginx` est redémarré « due to required oreade_vip start » : la VIP
  repart d'abord, nginx suit, sur le même nœud.
- **La perte d'un nœud se traduit par un `Start` sur le survivant** (scénario
  perte de n1) ; perdre le nœud inactif ne change rien.
- **Avec `stonith-enabled=false`**, la reprise se fait sans étape de fencing.
  La comparaison avec un CIB où le stonith est actif et outillé est dans
  le bonus avancé 2 ci-dessus (et dans la section 5 de `preuves-bonus.txt`).

## Limites

- `crm_simulate` calcule des transitions **sans durée** : aucun RTO ne sort
  de ces simulations (les RTO réels sont dans [tp2-bascules.md](tp2-bascules.md)).
- Les événements sont injectés ; le compteur `fail-count` est modifié dans la
  copie en mémoire du CIB, pas en production.
- Une copie du CIB avec `stonith-enabled=true` et `fence_dummy` a été bricolée
  par script (`mkcib.py`, hors rendu) pour la démonstration de fencing ; ce
  n'est pas une configuration de production.
- La production n'a pas changé : groupe `oreade_web` sur n1, `stonith-enabled:
  false`, `no-quorum-policy: ignore`.
