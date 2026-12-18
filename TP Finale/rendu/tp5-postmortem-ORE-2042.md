# Post-mortem ORE-2042 — Split-brain du cluster OréadeTrack

**Incident :** partition du lien Corosync entre n1 et n2, les deux nœuds portent la VIP.
**Date :** 18 décembre 2026 (heures UTC). **Lab :** adm 10.0.10.61, n1 10.0.10.62, n2 10.0.10.63, VIP 10.0.10.240.
**Règle :** sans coupable. On corrige l'environnement et les procédures.

> **Configuration historique :** cet incident a été réalisé sur la configuration historique du cluster, avant l'installation du QDevice. À ce moment, `two_node: 1` était actif et la politique de quorum n'était pas celle de la configuration finale (qui utilise un vote tiers et `no-quorum-policy=stop`).

---

## 1. Résumé

Le lien Corosync entre n1 et n2 a été coupé pendant un test de résilience (règles nftables bloquant UDP 5405 sur les deux nœuds). Avec `two_node: 1` (configuration historique), chaque nœud s'est déclaré seul avec quorum et a gardé ou pris le groupe `oreade_web` : les deux nœuds ont porté la VIP 10.0.10.240 en même temps (double portage, split-brain). Zabbix l'a détecté en moins de 30 secondes ; le cluster a été rétabli sans redémarrer de VM, avec une seule VIP sur n1.

## 2. Impact

- **Durée totale de traitement de l'incident : 8 min 12 s**, entre le début de l'injection à 11:10:03 et la vérification du rétablissement à 11:18:15.
- **Double portage de la VIP :** situation confirmée au plus tard à **11:13:28** et corrigée pendant l'intervention commencée à **11:15:03**, avec résolution de l'alerte de portage à **11:15:30**. La durée exacte du double portage n'est pas déterminable avec précision à partir des seules observations horodatées actuellement présentées.
- **Coupure totale du lien Corosync :** de 11:10:03 à 11:17:29 (les deux nœuds se revoient à 11:17:29 ; vérification complète à 11:18:15).
- **Périmètre :** tout le cluster `oreade-ha` (redondance perdue, deux porteurs de la VIP). Aucun autre service.
- **Visibilité client :** aucune erreur constatée depuis `adm` : `curl http://10.0.10.240/health` a répondu 200 pendant le double portage (11:12:25) et après (11:19:07). Explication : le cache ARP d'`adm` pointait vers un seul MAC, celui de n2 (`bc:24:11:8c:2d:da`). Le risque réel était une alternance/incohérence des réponses selon le MAC appris par chaque client, et l'impossibilité de garantir la cohérence des données servies.
- **Pendant le rétablissement :** brève alerte `VIP indisponible` du 11:15:23 au 11:15:51 (28 s), pendant l'arrêt de n2 ; le service est resté assuré par n1 (curl 200 à 11:15:36).

## 3. Chronologie (chaque ligne est sourcée)

| Heure UTC | Événement | Source |
|---|---|---|
| 11:09:37 | État initial sain : n1 porte `oreade_vip` et `oreade_nginx` Started n1 ; Corosync écoute sur 10.0.10.62:5405 | `ore-2042-partition.txt` (sortie pcs status, ss) |
| 11:10:03 | Injection : règles `nft` `output udp dport 5405 drop` et `input udp sport 5405 drop` posées sur n1 | `ore-2042-partition.txt` |
| 11:10:04 | n1 et n2 (journal) : `[KNET] link: host 2/1 link: 0 is down`, `host ... has no active links` | `journalctl -u corosync` |
| 11:10:05–11:10:06 | `[TOTEM] Token has not been received in 2250 ms`, `A processor failed, forming new configuration` | `journalctl -u corosync` |
| 11:10:10 | n1 forme le membre 1.23, n2 le membre 2.23 : `Members[1]` chaque côté | `journalctl -u corosync` |
| 11:10:27 | Zabbix : **PROBLEME High — OreadeTrack - cluster degrade** | `alerts.log` |
| 11:10:29 | Injection des mêmes règles sur n2 | `ore-2042-partition.txt` |
| 11:10:30 | Zabbix : **PROBLEME Disaster — OreadeTrack - split-brain suspecte** (valeur : porteur n1 = 1) | `alerts.log` |
| 11:11:30 | n1 : `Current DC: n1 - partition with quorum`, `Online: [n1]`, `OFFLINE: [n2]`, `Started n1` ; `corosync-cfgtool -s` : nodeid 2 `disconnected` | `ore-2042-symptomes.txt` |
| 11:11:56 | n2 : `Current DC: n2 - partition with quorum`, `Online: [n2]`, `OFFLINE: [n1]`, `Started n2` ; nodeid 1 `disconnected` | `ore-2042-symptomes.txt` |
| 11:12:25 | adm : 3 `curl` VIP → 200 (0,23 ms) ; `ip neigh` : `lladdr bc:24:11:8c:2d:da` (n2) | `ore-2042-symptomes.txt` |
| 11:13:03 | n1 : `10.0.10.240/24` présent (MAC `bc:24:11:80:49:29`) | `ore-2042-preuves.txt` |
| 11:13:28 | n2 : `10.0.10.240/24` présent (MAC `bc:24:11:8c:2d:da`) — **deux porteurs confirmés** | `ore-2042-preuves.txt` |
| 11:15:03 | n2 : `systemctl stop pacemaker` puis `stop corosync` ; VIP retirée de n2 (0) | `ore-2042-restauration-1.txt` |
| 11:15:23 | Zabbix : PROBLEME Disaster — OreadeTrack - VIP indisponible | `alerts.log` |
| 11:15:30 | Zabbix : RESOLU OreadeTrack - split-brain suspecte (durée 5m 0s) | `alerts.log` |
| 11:15:36 | n1 : `Online: [n1]`, `OFFLINE: [n2]`, `Started n1`, VIP sur n1 ; client `curl` → 200 | `ore-2042-restauration-1.txt` |
| 11:15:51 | Zabbix : RESOLU OreadeTrack - VIP indisponible (durée 28 s) | `alerts.log` |
| 11:16:36 | n2 : `nft flush chain inet filter input/output` | `ore-2042-restauration-2.txt` |
| 11:17:02 | n1 : `nft flush chain inet filter input/output` | `ore-2042-restauration-2.txt` |
| 11:17:27 | n2 : `systemctl start corosync`, 4 s, `systemctl start pacemaker` | `ore-2042-restauration-2.txt` |
| 11:17:29 | n1 (journal) : `KNET rx: host 2 link 0 is up`, `QUORUM Members[2]: 1 2`, `new membership (1.2c)` | `journalctl -u corosync` |
| 11:18:15 | n1 : `Online: [n1 n2]`, `Started n1` ; `corosync-cfgtool` : nodeid 2 `connected` ; n2 : `vip.local = 0` | `ore-2042-restauration-2.txt` |
| 11:19:07 | adm : `curl` VIP → 200 ; `ip neigh` → `bc:24:11:80:49:29` (n1) | `ore-2042-restauration-2.txt` |
| 11:20:30 | Zabbix : RESOLU OreadeTrack - cluster degrade (durée 10m 2s) | `alerts.log` |
| 11:22:01 | Zabbix : 0 problème actif | `ore-2042-final.txt` |

## 4. Cause racine

**Cause déclenchante :** les règles nftables posées sur n1 et n2 pour simuler une panne réseau bloquent le trafic Corosync UDP 5405 entre les deux nœuds. Le lien de cœur est coupé ; Corosync forme deux membres d'un seul nœud.

**Cause racine (différente de la déclenchante) :** le cluster est configuré avec **`two_node: 1`**, sans qdevice ni mécanisme de majorité (configuration historique de l'incident). Avec deux nœuds, une coupure du lien ne laisse aucune majorité : le quorum est forcé à 1, donc **chaque** moitié se croit légitime et garde les ressources. Le choix « 2 nœuds = redondant » n'a pas été vérifié pour le cas de la partition, et la recette d'exploitation ne testait que l'arrêt d'un service (disable/bascule), pas la coupure du lien de cœur.

**Les cinq pourquoi :**
1. **Pourquoi les deux nœuds portent-ils la VIP ?** Parce que chacun s'est déclaré seul membre du cluster avec quorum et a démarré (ou gardé) le groupe `oreade_web`.
2. **Pourquoi chacun garde-t-il le quorum ?** Parce que `corosync.conf` contenait `two_node: 1` : le quorum tient avec un seul vote, et aucun qdevice n'apportait de vote tiers.
3. **Pourquoi le cluster n'a-t-il pas de vote tiers ?** Parce que le cluster a été conçu en deux nœuds sans témoin (qdevice), sans politique de fencing ni de partition.
4. **Pourquoi cette faiblesse n'a-t-elle pas été vue avant ?** Parce que les tests d'exploitation ont couvert l'arrêt d'une ressource (`pcs resource disable`) et la bascule, mais jamais la coupure du lien Corosync entre n1 et n2.
5. **Pourquoi la coupure du lien n'était-elle pas dans la recette ?** **(Cause racine)** Parce que la revue de conception d'exploitation a validé « 2 nœuds = redondant » sans checklist des modes de panne d'un service réparti (partition réseau, quorum, témoin, cohérence des données). C'est un manque de méthode et de recette, pas une faute de personne.

## 5. Détection

- **Qui/quoi :** Zabbix (serveur sur `adm`).
  - `OreadeTrack - cluster degrade` (High), déclencheur 25308, levé à **11:10:27 UTC** — 24 s après le blocage sur n1 (11:10:03). Il s'appuie sur `min(/n1/cluster.nodes.online,3m)<2 or min(/n2/cluster.nodes.online,3m)<2` : au moins une mesure de la fenêtre indique moins de 2 nœuds en ligne ; ici n1 et n2 déclarent chacun 1 nœud en ligne.
  - `OreadeTrack - split-brain suspecte` (Disaster), déclencheur 25309, levé à **11:10:30 UTC** — 1 s après le blocage sur n2 (11:10:29), 27 s après le début de l'incident. Il combine les deux clés maison : somme des porteurs = 2 ≠ 1 (double portage).
- **Ce que la détection n'a pas vu :** `VIP indisponible` ne s'est pas levée, car la VIP répondait encore (un seul MAC dans le cache ARP d'adm). C'est le croisement de deux points de vue (n1 + n2) qui a révélé le problème.
- **Délai global :** 24 secondes après la première injection ; alerte écrite dans `alerts.log` aux mêmes heures (11:10:27 et 11:10:30).

## 6. Bien / mal fonctionné

**Bien fonctionné :**
- La supervision a détecté le double portage en moins de 30 secondes sans regarder le cluster, grâce aux clés maison et au déclencheur combinant n1 et n2.
- Le journal de Corosync a donné une preuve claire (`link is down`, `Token has not been received`, deux membres distincts).
- Le runbook a évité le mauvais réflexe (redémarrer les VM) et l'ordre de rétablissement a fonctionné du premier coup : isoler n2, retirer le blocage, relancer Corosync puis Pacemaker, sans interruption prolongée du service.
- Le client n'a pas subi de coupure visible (service toujours assuré par n1/n2), même si c'est en partie dû à la chance du cache ARP.

**Mal fonctionné / manqué :**
- `two_node: 1` sans qdevice : le split-brain était structurellement possible et n'a été découvert qu'au moment du test.
- Le `curl` à 200 a donné une fausse confiance : le client ne voit pas un split-brain.
- Aucun déclencheur n'a signalé le changement de porteur au moment de la formation des deux membres (la bascule n'a pas été vue pendant le split-brain : les deux porteurs étaient à 1, la bascule n'était pas le bon signal).
- Les règles nftables de test ont été posées à la main, avec une injection en deux temps (11:10:03 sur n1, 11:10:29 sur n2) à cause de la lenteur des connexions SSH ; le décalage a faussé la chronologie d'environ 26 secondes.
- Le lab n'a pas de mécanisme de nettoyage automatique des règles de test.

## 7. Actions correctives

**Déjà réalisé (bonus 4, configuration actuelle) :**
- Installation du QDevice : `corosync-qnetd` sur `adm`, `corosync-qdevice` sur n1 et n2 ; 3 votes attendus, quorum à 2 ; `two_node: 1` retiré de `corosync.conf`.
- Configuration de `no-quorum-policy=stop` : un nœud sans quorum arrête ses ressources.
- Test de partition réseau UDP 5405 avec la nouvelle configuration : n1 seul garde les ressources (quorate 2/3 votes), n2 affiche `partition WITHOUT quorum`, `oreade_vip`/`oreade_nginx` Stopped, nginx inactive, VIP absente ; client servi en 200.
- Vérification du retour à un état sain après retrait des règles : 2 nœuds Online, 3 votes, `Quorate Qdevice`, `oreade_web Started n1`, 0 problème actif.

**Reste à faire :**

| # | Action | Type | Propriétaire | Échéance |
|---|---|---|---|---|
| 1 | Installer et tester un **système de fencing** (agent hyperviseur type `fence_pve`/`fence_virsh`), car `stonith-enabled: false` et le quorum ne remplace pas STONITH (nœud figé gardant le quorum). | Technique | Équipe exploitation | Avant mise en production |
| 2 | **Isoler davantage l'arbitre QDevice** : déplacer `corosync-qnetd` sur une machine ou un site indépendant de l'hôte Proxmox des nœuds ; tester la perte de l'arbitre. | Technique | Équipe infrastructure | Avant mise en production |
| 3 | **Compléter les tests de panne** : perte simultanée de l'arbitre et du lien Corosync, nœud figé conservant des ressources, perte d'un nœud ; documenter les résultats. | Technique / méthode | Équipe exploitation | J+7 |
| 4 | **Industrialiser le nettoyage des règles réseau de test** : script unique horodaté avec `trap` de nettoyage ou passage par Ansible ; interdire les règles manuelles hors procédure. | Technique / processus | Équipe infrastructure | J+7 |
| 5 | **Encadrer la recette** : ajouter le test de partition aux critères de validation (un seul porteur, pas de double `Started`, retour à 0 problème) et faire un exercice à blanc trimestriel avec mise à jour du runbook. | Non technique / méthode | Responsable exploitation / formateur | J+15 puis trimestriel |

## 8. Leçons

- **Deux nœuds avec `two_node: 1` ne tolèrent pas une partition réseau.** Le quorum n'est pas une preuve de cohérence : avec deux nœuds, il faut un témoin (qdevice) et une politique de quorum explicite ; le fencing reste nécessaire pour les nœuds figés.
- **Tester la panne du lien, pas seulement l'arrêt d'un service.** `disable`, `enable` et la bascule ne simulent pas la défaillance la plus dangereuse d'un cluster : la division en deux.
- **Un client qui répond 200 ne prouve pas que le service est sain.** En split-brain, le cache ARP masque le second porteur. Il faut croiser le point de vue client, le point de vue de chaque nœud et celui du cluster.
- **La supervision doit porter sur l'état de la redondance** (nombre de porteurs de VIP, nœuds vus par chaque nœud), pas seulement sur les hôtes.
- **Un runbook avec un ordre précis évite d'aggraver.** Isoler le nœud en trop d'abord, retirer la cause, remettre dans le cluster ensuite : aucune VM redémarrée, service maintenu.
- **Les incidents sans coupable se corrigent dans les processus** : recette de validation, checklist de conception, exercice à blanc et formation de l'astreinte valent autant que la correction technique.
