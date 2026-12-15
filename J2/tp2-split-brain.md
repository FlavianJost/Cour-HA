# TP2 — Bonus 1 : démonstration réelle du split-brain

> **Niveau de criticité : critique**
> **Impact : corruption possible des données**

Preuves brutes : [tp2-split-brain.txt](tp2-split-brain.txt) (sorties complètes,
15 décembre 2026, horodatages UTC).

Ce test vérifie sur la production le risque annoncé dans
[tp2-two-node.md](tp2-two-node.md) : `two_node: 1` + `no-quorum-policy=ignore`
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
   de reprendre le service (voir [tp2-fencing.md](tp2-fencing.md)).
3. Retirer `two_node: 1` et `no-quorum-policy=ignore` dès qu'il y a un témoin.

## Réserves

- Test réalisé **une seule fois** ; les cinq `curl` venaient de la table ARP de
  `adm`, pas d'un équilibrage.
- Pendant la coupure, les deux nœuds portaient la même IP : aucune capture de
  trafic n'a été faite, seules les sorties `ip addr` et `pcs status` font foi.
- Les règles `nft` ont été supprimées ; la table `inet split` n'existe plus
  (`nft list tables` → `table inet filter` seulement).
- La perte de la VIP pour les clients n'a pas été mesurée pendant ce test.
