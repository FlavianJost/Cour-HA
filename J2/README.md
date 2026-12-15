# TP2 — Cluster de haute disponibilité Pacemaker/Corosync

Module **Architecture de systèmes répartis** — BTC2, Jour 2/5.
Réalisation sur l'infrastructure **Proxmox VE** de Flavian, en conteneurs LXC.
Manipulations du **15 décembre 2026**.

Les trois VM VirtualBox de l'énoncé (`adm`, `n1`, `n2` sous Debian 12) sont
remplacées par trois conteneurs Debian 12 du nœud `pve`. Les missions, les
commandes et les critères restent ceux de l'énoncé ; les adaptations sont
listées au §1.

> ### Verdict
>
> Le cluster répond aux objectifs pédagogiques.
>
> Cependant il n'est pas acceptable en production car :
>
> - pas de fencing actif ([tp2-fencing.md](tp2-fencing.md)) ;
> - pas de qdevice ([tp2-split-brain.md](tp2-split-brain.md)) ;
> - stockage non répliqué (limite du TP1) ;
> - split-brain démontré expérimentalement ([tp2-split-brain.md](tp2-split-brain.md)).

## Les livrables

| Livrable attendu (énoncé) | Fichier |
| --- | --- |
| 1. `tp2-cluster.txt` — `pcs status`, `corosync-cfgtool -s`, `crm_node -l`, extrait quorum de `corosync.conf` | [tp2-cluster.txt](tp2-cluster.txt) |
| 2. `tp2-two-node.md` — explication de `two_node: 1` et de ses risques | [tp2-two-node.md](tp2-two-node.md) |
| 3. `tp2-ressources.txt` — `pcs resource config oreade_web` + `pcs property config` (+ `pcs resource defaults`, `pcs constraint --full`, failcounts) | [tp2-ressources.txt](tp2-ressources.txt) |
| 4. `tp2-bascules.md` — tableau 3.4, cinq RTO mesurés, extrait de journal 3.3 | [tp2-bascules.md](tp2-bascules.md) |
| 5. Les cinq logs `/tmp/tp2-*.log` | `logs/` (voir tableau ci-dessous) |
| 6. `tp2-reponses.md` — les questions 1.3, 2.4 et 3.1 | [tp2-reponses.md](tp2-reponses.md) |
| 7. Snapshot `fin-TP2` sur les trois nœuds | Snapshots Proxmox `fin-TP2` sur 130 (`adm`), 131 (`n1`), 132 (`n2`) |
| Mission bonus — préférence de nœud et simulation | [tp2-bonus.md](tp2-bonus.md) |
| Bonus avancé 1 — démonstration réelle du split-brain | [tp2-split-brain.md](tp2-split-brain.md) |
| Bonus avancé 2 — fencing (STONITH), documenté et simulé | [tp2-fencing.md](tp2-fencing.md) |
| Bonus ultime — simulations avancées sur le CIB | [tp2-simulations-avancees.md](tp2-simulations-avancees.md) |
| Captures d'écran des sorties console | `captures/` — voir §9 |

Fichiers de preuve supplémentaires :

- [tp2-validation.txt](tp2-validation.txt) — `curl` sur la VIP (`Servi par :
  n1`, `/health` = `ok`), `ip -4 addr` sur n1, `systemctl is-active nginx` sur
  les deux nœuds.
- [tp2-journal-3.3.txt](tp2-journal-3.3.txt) — extrait `journalctl` de la
  mission 3.3 (extinction de n2, retour de n2).
- [tp2-move-contrainte.txt](tp2-move-contrainte.txt) — sortie brute du
  `move-with-constraint` (contrainte `cli-prefer-oreade_web`) et du `clear`.
- [tp2-rto.txt](tp2-rto.txt) — calculs de RTO reproductibles sur les cinq
  journaux.
- [tp2-bonus.txt](tp2-bonus.txt) — sorties brutes du bonus (contrainte
  `prefers n1=50`, `crm_simulate`, scores).
- [tp2-split-brain.txt](tp2-split-brain.txt) — sorties brutes du test de
  split-brain (nft, pcs status des deux nœuds, retour à la normale).
- [tp2-simulations-avancees.txt](tp2-simulations-avancees.txt) — sorties
  brutes de `crm_simulate` (quatre scénarios + fencing).

Note sur l'état courant : `tp2-cluster.txt`, `tp2-ressources.txt` et
`tp2-validation.txt` ont été relevés avant le bonus (fin de la mission 3.3 :
groupe sur n1, `pcs constraint --full` vide). Après le bonus, le groupe est
sur n2 avec la contrainte `location-oreade_web-n1-50` (voir §5).

## 1. Infrastructure et adaptations

| Hôte | VMID | Adresse | Rôle |
| --- | --- | --- | --- |
| `adm` | 130 | 10.0.10.61 | client de test, sonde `watch-vip.sh` |
| `n1` | 131 | 10.0.10.62 | nœud du cluster `oreade-ha` |
| `n2` | 132 | 10.0.10.63 | nœud du cluster `oreade-ha` |

- Logiciels relevés : `Pacemaker 2.1.5`, `Corosync 3.1.7`, `pcs 0.11.5`,
  `resource-agents 4.12.0`, `nginx 1.22.1`.
- Cluster `oreade-ha` : 2 nœuds, transport `knet` en UDP, lien 0 sur `eth0`
  (`corosync-cfgtool -s` : `nodeid 1 localhost` / `nodeid 2 connected`).
- VIP : **10.0.10.240/24**, nom d'usage `www.oreade.lab`.
- Horloges : conteneurs et `adm` en UTC.

| Énoncé | Réalisation | Raison |
| --- | --- | --- |
| VM VirtualBox Debian 12 | conteneurs LXC Debian 12 sur `pve` | infrastructure disponible |
| 192.168.56.0/24 | 10.0.10.0/24 | réseau réel du lab |
| VIP 192.168.56.100 | VIP 10.0.10.240 | 10.0.10.100 est déjà utilisée dans le LAN |
| `enp0s8` | `eth0` | nom de l'interface du conteneur |
| `VBoxManage controlvm "oreade-n1" poweroff` | `pve_guest_power stop` sur le conteneur actif (VMID 132), `start` pour le retour | même effet : arrêt brutal du nœud, puis redémarrage |
| Snapshot VirtualBox `fin-TP2` | snapshots Proxmox `fin-TP2` sur 130, 131, 132 | — |

Prérequis TP1 (nettoyage) réalisés sur n1 et n2 :

- keepalived `disabled` / `inactive`, VIP absente : `ip -4 addr show eth0 |
  grep -c 10.0.10.240` → `0` ;
- nginx `disabled` sur les deux nœuds (`systemctl is-enabled nginx` →
  `disabled`) ;
- noms `n1`, `n2`, `adm` ajoutés dans `/etc/hosts` de n1 et n2 (Proxmox n'y
  avait mis que le nom de chaque conteneur) ;
- mot de passe `hacluster` posé sur les deux nœuds (`chpasswd`), `pcsd`
  actif.

## 2. Mission 1 — construire le cluster

Commandes exécutées sur n1 (Debian 12, pcs 0.11.5) :

    systemctl stop pacemaker corosync
    pcs cluster destroy
    systemctl enable --now pcsd
    echo 'hacluster:Oreade2026!' | chpasswd       # sur n1 et n2
    pcs host auth n1 n2 -u hacluster -p 'Oreade2026!'
    pcs cluster setup oreade-ha n1 n2 --force
    pcs cluster start --all
    pcs cluster enable --all

Résultat dans [tp2-cluster.txt](tp2-cluster.txt) : `2 nodes configured`,
`Online: [ n1 n2 ]`, `partition with quorum`, `LINK ID 0 udp addr =
10.0.10.62` avec `nodeid 2: connected`, `crm_node -l` → `1 n1 member`,
`2 n2 member`, et dans `corosync.conf` :

    quorum {
        provider: corosync_votequorum
        two_node: 1
    }

Explication de `two_node: 1` : [tp2-two-node.md](tp2-two-node.md).

## 3. Mission 2 — les ressources du service

Ordres exécutés sur n1 :

    systemctl disable --now nginx                  # sur n1 et n2
    pcs property set stonith-enabled=false
    pcs property set no-quorum-policy=ignore
    pcs resource defaults update resource-stickiness=100
    pcs resource create oreade_vip ocf:heartbeat:IPaddr2 \
        ip=10.0.10.240 cidr_netmask=24 nic=eth0 \
        op monitor interval=10s timeout=20s --group oreade_web
    pcs resource create oreade_nginx systemd:nginx \
        op monitor interval=15s timeout=30s \
        op start timeout=60s op stop timeout=60s --group oreade_web
    pcs resource meta oreade_nginx migration-threshold=2 failure-timeout=120s

Configuration obtenue ([tp2-ressources.txt](tp2-ressources.txt)) :

- groupe `oreade_web` : `oreade_vip` (IPaddr2, 10.0.10.240/24 sur `eth0`,
  moniteur 10 s/20 s) puis `oreade_nginx` (systemd:nginx, moniteur 15 s/30 s,
  start/stop 60 s, `migration-threshold=2`, `failure-timeout=120s`) ;
- propriétés : `stonith-enabled: false`, `no-quorum-policy: ignore` ;
- défauts : `resource-stickiness=100` ;
- `pcs constraint --full` : vide — c'est le groupe qui porte l'ordre et la
  colocalisation.

Validation ([tp2-validation.txt](tp2-validation.txt)) : `curl` sur la VIP →
`Servi par : <strong>n1</strong>`, `/health` → `HTTP/1.1 200 OK`, `ok`,
`X-Served-By: n1` ; VIP sur n1 seulement ; nginx `active` sur n1, `inactive`
sur n2 ; `pcs resource failcount show` → `No failcounts`.

Réponses aux questions 1.3, 2.4 et 3.1 : [tp2-reponses.md](tp2-reponses.md).

## 4. Mission 3 — les bascules et leur coût

Les cinq scénarios sont mesurés avec `watch-vip.sh` sur `adm`. Tableau
complet, protocole, extrait de journal et réserves :
[tp2-bascules.md](tp2-bascules.md).

| Scénario | RTO mesuré | Lignes `000` | Journal |
| --- | --- | --- | --- |
| 3.1 standby n1 | 2,577 s | 4 | `logs/tp2-3.1-standby.log` |
| 3.1 move vers n1 | 3,091 s | 5 | `logs/tp2-3.1-move.log` |
| 3.2 1ᵉʳ kill (redémarrage sur place) | 7,217 s | 13 | `logs/tp2-3.2-kill1.log` |
| 3.2 2ᵉ kill (migration vers n2) | 11,324 s | 21 | `logs/tp2-3.2-kill2.log` |
| 3.3 poweroff n2 (reprise sur n1) | 9,595 s | 4 | `logs/tp2-3.3-poweroff.log` |

Après redémarrage de n2, le groupe reste sur n1
(`resource-stickiness=100`, pas de préemption) : `pcs status` dans
[tp2-cluster.txt](tp2-cluster.txt), capture du 15/12 10:22 UTC.

## 5. Mission bonus — préférence de nœud et simulation à froid

Réalisée. Détail complet dans [tp2-bonus.md](tp2-bonus.md), sorties brutes
dans [tp2-bonus.txt](tp2-bonus.txt).

1. `pcs resource move oreade_web n2` : le groupe passe sur n2 ; pcs 0.11
   supprime seul sa contrainte (`pcs constraint --full` vide).
2. `pcs constraint location oreade_web prefers n1=50` : contrainte
   `location-oreade_web-n1-50` (`Node n1 (score:50)`).
3. `crm_simulate -LS` (CIB réel) : `Transition Summary:` vide, aucune action.
   Le groupe reste sur n2.
4. Simulations sur une copie du CIB (`crm_simulate -x <copie> -S`), sans
   toucher à la production : poids 50, 100, 200 → aucune action ; poids 201
   et 250 → `Move oreade_vip ( n2 -> n1 )`, `Move oreade_nginx ( n2 -> n1 )`.

Réponses :

- Avec `prefers n1=50` et `resource-stickiness=100`, le groupe **ne revient
  pas** sur n1 : la stickiness vaut 100 par ressource (200 au total pour les
  deux ressources du groupe), plus que la préférence 50.
- Il faut un poids **supérieur à 200**, donc **201** au minimum.

État en production après le bonus : contrainte `location-oreade_web-n1-50`
présente, groupe d'abord sur n2 (captures), puis resté sur **n1** après le test
de split-brain (§6). Le snapshot `fin-TP2` reste celui de la fin de la
mission 3.3 (groupe sur n1, sans cette contrainte).

## 6. Bonus avancés — split-brain réel, fencing, simulations

### 6.1 Démonstration réelle du split-brain ([tp2-split-brain.md](tp2-split-brain.md))

Coupe du lien Corosync par `nft` (UDP 5405 en entrée et en sortie sur n1 et
n2), observation, puis suppression des règles :

- n1 : `Online: [ n1 ]`, `OFFLINE: [ n2 ]`, `partition with quorum`, groupe
  `Started n1`, VIP `10.0.10.240/24` **présente** ;
- n2 : `Online: [ n2 ]`, `OFFLINE: [ n1 ]`, `partition with quorum`, groupe
  `Started n2`, VIP `10.0.10.240/24` **présente** elle aussi ;
- six `curl` depuis `adm` répondent `Servi par : n1` (table ARP), alors que
  les deux nœuds portent la VIP ;
- après rétablissement : `Online: [ n1 n2 ]`, groupe `Started n1`, n2 sans
  VIP et nginx `inactive`, `No failcounts`.

C'est la preuve du risque : `two_node: 1` + `stonith-enabled=false` +
`no-quorum-policy=ignore` = deux maîtres, deux VIP.

### 6.2 Fencing ([tp2-fencing.md](tp2-fencing.md))

Documenté (chaîne production : Pacemaker → STONITH/IPMI → extinction forcée →
reprise sur l'autre nœud ; variante watchdog) et simulé sur trois copies du
CIB (`crm_simulate -f n1 -S`) :

| Cas | Résultat simulé |
| --- | --- |
| A. `stonith-enabled=false` (production) | `Start oreade_vip ( n2 )`, `Start oreade_nginx ( n2 )` — reprise sans vérifier que n1 est éteint |
| B. `stonith-enabled=true`, aucun dispositif | transition **vide** ; `n1: UNCLEAN (offline)`, ressources toujours `Started n1 (UNCLEAN)` |
| C. `stonith-enabled=true` + `fence_dummy` (`stonith_n1`, `stonith_n2`) | `Fence (reboot) n1 'peer is no longer part of the cluster'`, puis `Move` VIP et nginx vers n2 |

### 6.3 Simulations avancées ([tp2-simulations-avancees.md](tp2-simulations-avancees.md))

Sur le CIB exporté (`cibadmin -Q > /tmp/cib-production.xml`, 96 lignes) :

| Scénario | Transition simulée |
| --- | --- |
| Perte de n1 (actif) `-d n1` | `Start oreade_vip ( n2 )`, `Start oreade_nginx ( n2 )` |
| Perte de n2 (inactif) `-d n2` | aucune action |
| Perte de nginx, 1ᵉʳ échec du moniteur 15 s | `Recover oreade_nginx ( n1 )` |
| Perte de nginx, 2ᵉ échec (`migration-threshold=2`) | `Move oreade_vip ( n1 -> n2 )`, `Recover oreade_nginx ( n1 -> n2 )` |
| Perte de la VIP (moniteur 10 s) | `Recover oreade_vip ( n1 )`, `Restart oreade_nginx ( n1 ) due to required oreade_vip start` |

## 7. Critères de réussite — état

| Critère | État | Preuve |
| --- | --- | --- |
| `pcs status` : `Online: [ n1 n2 ]` et `partition with quorum` | OK | `tp2-cluster.txt` |
| groupe `oreade_web` `Started` sur un seul nœud (deux ressources) | OK | `tp2-cluster.txt` |
| `systemctl is-enabled nginx` → `disabled` sur les deux nœuds | OK | commande du §1 ; `status` validé |
| `curl http://10.0.10.240/health` → `ok` | OK | `tp2-validation.txt` |
| `pcs node standby` déplace le service en moins de 15 s | OK : 2,577 s | `tp2-bascules.md` |
| Deux `pkill` consécutifs déplacent le groupe, `failcount` le prouve | OK : `failcount n1 = 2` puis migration vers n2 | `tp2-bascules.md` |
| Après extinction brutale puis redémarrage du nœud actif, le service ne revient pas tout seul | OK : groupe resté sur n1 | `tp2-cluster.txt` |
| `pcs constraint --full` sans contrainte résiduelle de move | OK : `cli-prefer-oreade_web` retirée | `tp2-ressources.txt`, `tp2-bonus.md` |
| Snapshot `fin-TP2` sur les trois nœuds | OK (Proxmox 130/131/132) | inventaire Proxmox |

## 8. Réserves — ce qui n'est pas prouvé

- **Bonus** : le poids 201 n'a été vérifié qu'en simulation sur une copie du
  CIB (`crm_simulate -x`), pas en production ; la production garde le poids 50.
- **Split-brain** : rejoué et prouvé le 15/12 par coupe `nft` (UDP 5405), un
  seul essai (`tp2-split-brain.md`).
- **Fencing** : simulé sur copies du CIB (`fence_dummy`), **pas actif** en
  production (`stonith-enabled=false`).
- **Simulations avancées** : transitions `crm_simulate` sans durée ; pas de
  RTO simulé.
- **Fencing** : absent (`stonith-enabled=false`) ; aucune contre-mesure
  `qdevice` mise en place (TP5).
- **3.2** : RTO dépendant de l'intervalle du moniteur (15 s) ; un seul essai
  retenu par scénario. Deux essais écartés (2ᵉ kill à plus de 120 s du 1ᵉʳ :
  `failure-timeout=120s` avait remis le compteur à zéro, pas de migration).
- **Journal `tp2-3.2-kill1.log`** : coupé à la fin de la 1ʳᵉ panne ; le 2ᵉ
  kill a son propre journal.
- **Instant exact des ordres** : non chronométré ; RTO calculé entre deux
  réponses de la sonde (~0,5 s de granularité).
- **Panne réseau entre n1 et n2** : non simulée.
- **Stockage partagé** : absent (limite du TP1 toujours ouverte).


## 9. Captures de la console

Les commandes ont été tapées dans le terminal partagé (n1, n2, adm et le
poste local). Captures attendues dans `captures/` :

| Fichier | Contenu de l'écran |
| --- | --- |
| `01-cluster-pcs-status.png` | n1 : `pcs status` (2 nodes, `partition with quorum`, groupe sur n1) |
| `02-cluster-appartenance.png` | n1 : `pcs status corosync`, `corosync-cfgtool -s`, `crm_node -l`, `grep -A6 quorum /etc/corosync/corosync.conf` |
| `03-ressources-config.png` | n1 : `pcs resource config oreade_web` |
| `04-ressources-proprietes.png` | n1 : `pcs property config`, `pcs resource defaults`, `pcs constraint --full`, `pcs resource failcount show` |
| `05-validation-vip.png` | adm : `curl` sur la VIP (`Servi par : n1`) et `/health` (`200 OK`, `ok`, `X-Served-By: n1`) |
| `06-validation-n1.png` | n1 : VIP `10.0.10.240` présente, `systemctl is-active nginx` (`active`), `systemctl is-enabled nginx` (`disabled`) |
| `07-validation-n2.png` | n2 : `systemctl is-enabled nginx` (`disabled`), `systemctl is-active nginx` (`inactive`), VIP absente |
| `08-rto.png` | poste local : résumé des cinq RTO depuis `rendu/tp2-rto.txt` |
| `09-bonus.png` | n1 : contrainte `prefers n1=50`, simulation poids 200 → transition vide, simulation poids 201 → `Move oreade_vip ( n2 -> n1 )` et `Move oreade_nginx ( n2 -> n1 )` |
| `10-journal-3-3.png` | n1 : extrait `journalctl` de la mission 3.3 (`token timed out`, `Node n2 state is now lost`, `On loss of quorum: Ignore`, puis `Sync joined[1]: 2`) |

Les captures montrent l'état **actuel** (après le test de split-brain) :
groupe sur n1, contrainte `prefers n1=50`. Les fichiers de relevé
`tp2-cluster.txt`, `tp2-ressources.txt` et `tp2-validation.txt` montrent
l'état d'avant le bonus (groupe sur n1, sans contrainte).

## 10. Contenu du dossier

    README.md                  ce rapport
    tp2-cluster.txt            pcs status, pcs status corosync, corosync-cfgtool -s, crm_node -l, extrait quorum
    tp2-two-node.md            explication de two_node: 1 et de ses risques
    tp2-ressources.txt         pcs resource config, pcs property config, defaults, contraintes, failcounts
    tp2-bascules.md            tableau 3.4, cinq RTO, extrait de journal 3.3
    tp2-reponses.md            réponses aux questions 1.3, 2.4, 3.1
    tp2-validation.txt         curl VIP, ip addr, systemctl is-active nginx
    tp2-journal-3.3.txt        extrait journalctl de la mission 3.3
    tp2-move-contrainte.txt    sortie brute move-with-constraint + clear
    tp2-rto.txt                calculs de RTO sur les cinq journaux
    tp2-bonus.md               mission bonus : prédiction, simulation, réponses
    tp2-bonus.txt              sorties brutes du bonus
    tp2-split-brain.md         bonus 1 : split-brain réel (nft UDP 5405)
    tp2-split-brain.txt        sorties brutes du split-brain
    tp2-fencing.md             bonus 2 : fencing (STONITH) documenté et simulé
    tp2-simulations-avancees.md bonus ultime : simulations crm_simulate
    tp2-simulations-avancees.txt sorties brutes crm_simulate
    captures/                  captures de console (voir §9)
    logs/
      tp2-3.1-standby.log      sonde standby (274 lignes, 4 x 000)
      tp2-3.1-move.log         sonde move-with-constraint (317 lignes, 5 x 000)
      tp2-3.2-kill1.log        sonde 1er kill (120 lignes, 13 x 000)
      tp2-3.2-kill2.log        sonde 2e kill (178 lignes, 21 x 000)
      tp2-3.3-poweroff.log     sonde arrêt de n2 (275 lignes, 4 x 000)

Les journaux sont la copie de `/tmp/tp2-*.log` sur `adm` (lignes horodatées
seulement, préfixe SSH retiré).

## 11. Refaire

1. Conteneurs Debian 12 avec nginx + OréadeTrack (état de fin TP1) ; arrêter
   et désactiver keepalived ; `systemctl disable --now nginx` ; ajouter `n1`,
   `n2`, `adm` dans `/etc/hosts` des deux nœuds.
2. Sur n1 et n2 : `apt-get install -y pacemaker corosync pcs resource-agents`,
   `echo 'hacluster:Oreade2026!' | chpasswd`.
3. Sur n1 : voir les commandes du §2 puis du §3.
4. Pour chaque scénario : lancer `/home/oreade/watch-vip.sh >
   /tmp/tp2-<scenario>.log` sur `adm`, provoquer la bascule, arrêter la sonde
   (attention : `pkill -f watch-vip.sh` tue aussi la session SSH qui contient
   ce texte ; utiliser `pkill -f 'watch-[v]ip'`), ramener le journal.
5. Recalculer les RTO avec `rto.sh` / `rto-same.sh` (dans le dossier de
   travail, hors rendu).
6. Snapshots Proxmox `fin-TP2` sur 130, 131, 132.
7. Bonus : `pcs resource move oreade_web n2`, `pcs constraint location
   oreade_web prefers n1=50`, `crm_simulate -LS`, puis simulations sur des
   copies du CIB (`cibadmin -Q > /tmp/cib-bonus-50.xml`, modifier `score`,
   `crm_simulate -x <copie> -S`).
8. Bonus avancés : couper Corosync avec `nft` (table `inet split`, UDP
   5405 en entrée et en sortie sur n1 et n2), relever `pcs status` sur les
   deux nœuds, puis `nft delete table inet split` ; exporter le CIB
   (`cibadmin -Q > /tmp/cib-production.xml`) et rejouer les simulations de
   `tp2-simulations-avancees.md` (copies du CIB avec `stonith-enabled=true`
   et `fence_dummy` pour le fencing).
