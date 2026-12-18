# Bonus 4 — Sécurisation du cluster contre le split-brain (QDevice, quorum, fencing)

**Objectif :** déployer un Corosync QDevice comme arbitre, configurer les règles de quorum, étudier le fencing, simuler une partition et comparer avant/après.
**Statut :** qdevice et politique de quorum réalisés et testés en réel le 17/12/2026 ; fencing étudié, non activé (aucun dispositif de fencing dans le LXC). Heures UTC.

## 1. Déploiement du QDevice

| Élément | Détail réel |
|---|---|
| Paquet arbitre `corosync-qnetd 3.0.3-1+deb12u1` | installé sur `adm` (10.0.10.61), service `corosync-qnetd` actif, écoute TCP **5403** |
| Paquet `corosync-qdevice 3.0.3-1+deb12u1` | installé sur n1 et n2, service `corosync-qdevice` actif |
| `pcs` / `pcsd` | installé sur `adm` pour permettre la distribution des certificats qdevice ; `pcsd` actif sur 2224 |
| Déclaration | `pcs quorum device add model net host=10.0.10.61 algorithm=ffsplit` (12:57:15 UTC) |
| `corosync.conf` | bloc `quorum { provider: corosync_votequorum; device { model: net … algorithm: ffsplit host: 10.0.10.61 } }` ; **`two_node: 1` a disparu** (incompatible avec un qdevice) |
| État sain | `pcs quorum status` : `Expected votes: 3`, `Total votes: 3`, `Quorum: 2`, `Flags: Quorate Qdevice`, membres : n1 1 vote (`A,V,NMW`), n2 1 vote (`A,V,NMW`), **Qdevice 1 vote** |

## 2. Règle de quorum configurée

Avant le bonus, le cluster hérité du TP1 avait :
- `no-quorum-policy: ignore`
- `stonith-enabled: false`

J'ai configuré **`pcs property set no-quorum-policy=stop`** (vérifié : `pcs config` → `no-quorum-policy: stop`). Ainsi, un nœud qui perd le quorum arrête ses ressources au lieu de continuer à les gérer. `stonith-enabled` reste `false` (voir section 5).

## 3. Comparaison avant / après (trois expériences réelles)

Toutes les expériences utilisent la même injection : règles `nft` bloquant l'UDP 5405 (Corosync) sur n1 puis n2.

| Expérience | QDevice | `no-quorum-policy` | Résultat observé |
|---|---|---|---|
| **Avant** : ORE-2042 (11:10) | non | ignore | Les 2 nœuds : `partition with quorum` avec 1 vote chacun, `Started` sur n1 **et** n2, **2 porteurs de la VIP**. Zabbix : cluster dégradé + split-brain. |
| **Essai 1** (12:59:15 n1, 12:59:40 n2) | oui | **ignore** (inchangé) | n1 : quorate avec 2 votes sur 3 (n1 + Qdevice), VIP sur n1, `Started n1`. n2 : journal Corosync `This node is within the non-primary component and will NOT provide any services`, `Quorum lost` ; **mais** le journal Pacemaker montre `start oreade_vip` / `start oreade_nginx` sur n2 à 12:59:22–24, et n2 porte aussi la VIP. **Deux porteurs : le qdevice seul ne suffit pas si la politique de quorum laisse agir sans quorum.** |
| **Après configuration** (13:09:37 n1, 13:10:02 n2) | oui | **stop** | **n1** : `Quorate: Yes`, 2 votes sur 3 (n1 + Qdevice), `Current DC: n1 - partition with quorum`, `Online: [n1]`, `OFFLINE: [n2]`, `oreade_vip` et `oreade_nginx` **Started n1**, nginx actif, **VIP sur n1 (1)**. **n2** : `Current DC: n2 - partition WITHOUT quorum`, `Online: [n2]`, `oreade_vip` **Stopped**, `oreade_nginx` **Stopped**, nginx `inactive`, **VIP sur n2 (0)**. Journal n2 : `Quorum lost` (13:09:43), `Fencing and resource management disabled due to lack of quorum` (13:09:45). Client : `curl VIP /health` → **200** (13:13:19). Zabbix : `cluster degrade` (High) à 13:09:57, **pas de split-brain** (une seule VIP). |

**Retour à la normale après l'essai final** : retrait des règles nft sur n2 (13:14:01) et n1 (13:14:27). À 13:15:23 (n1) et 13:15:49 (n2) : `Quorate: Yes`, `Total votes: 3`, `Quorum: 2`, `Flags: Quorate Qdevice`, `Online: [n1 n2]`, `oreade_web Started n1` ; n2 : VIP 0 ; `corosync-qdevice active` sur les deux. Client : 200 à 13:16:16. Zabbix : `cluster degrade` RESOLU à 13:17:29, 0 problème actif.

Détails de l'essai 1 (pour mémoire, `alerts.log`) : `cluster degrade` 12:59:28, `split-brain suspecté` 12:59:30 → RESOLU 13:05:28, `bascule de la VIP` 13:05:28 → RESOLU 13:08:28 ; pendant le retour de la VIP sur n1 : `VIP indisponible` 13:07:50 → 13:08:20 et bref split-brain 13:07:58 → 13:08:00.

**Conclusion de la comparaison :** avec `two_node: 1` (avant), une partition donnait deux nœuds actifs et deux VIP. Avec le qdevice **et** `no-quorum-policy=stop`, la partition donne **un seul nœud actif** (celui qui garde le vote du QDevice) et le second arrête le service ; le client reste servi. Le qdevice seul, avec `ignore`, ne suffit pas : la règle de quorum compte autant que l'arbitre.

**Périmètre des résultats :** les résultats obtenus démontrent le comportement du cluster dans le scénario de partition réseau testé (blocage UDP 5405 entre n1 et n2, arbitre joignable). Ils ne prouvent pas la résistance à tous les scénarios de défaillance, notamment la perte simultanée de l'arbitre et d'un nœud, ou le blocage d'un nœud conservant des ressources actives.

## 4. Bénéfice et coût observés

- **Bénéfice :** plus de double porteur de VIP lors d'une coupure du lien de cœur ; le nœud perdant arrête proprement `oreade_vip` et `oreade_nginx` ; Zabbix voit la dégradation (`cluster degrade`) sans crier au split-brain.
- **Coût / compromis :** pendant la partition, le nœud perdant n'assure plus le service ; si le nœud gagnant tombait ensuite, le service serait indisponible (le nœud perdant n'a pas le quorum). On a préféré la cohérence à la disponibilité dans la partition, ce qui est le comportement attendu d'un cluster avec quorum.

## 5. Étude du fencing (non activé)

**Constat dans le lab :** `stonith-enabled: false`, `pcs stonith status` → `NO stonith devices configured`. Journal Pacemaker sur n2 : `Cluster does not have watchdog fencing device`. Les nœuds sont des conteneurs LXC : pas d'alimentation/IPMI à piloter, pas de watchdog fiable dans un conteneur non privilégié.

**Solutions étudiées :**

1. **Fencing par l'hyperviseur (recommandé pour un vrai lab Proxmox)** : déclarer un agent STONITH côté hôte (par exemple `fence_pve` ou `fence_virsh` via l'API Proxmox) avec un compte dédié et un délai de fencing ; le nœud survivant demande l'arrêt/redémarrage du conteneur fautif avant de reprendre les ressources. Limite : l'agent et ses identifiants doivent être sur un tiers de confiance (pas dans le conteneur), et l'hôte Proxmox devient une dépendance critique ; dans ce lab, les conteneurs et `adm` sont sur le même hôte physique, ce qui n'isole pas une panne d'hôte.
2. **SBD avec watchdog** : non retenu, car le watchdog matériel/virtuel n'est pas exposé de façon fiable dans les conteneurs LXC utilisés.
3. **Rester sans fencing dans le lab** : accepté ici, **à condition** de garder `no-quorum-policy=stop` et le qdevice, et de documenter la limite. Un nœud qui se bloque en gardant le quorum ne peut pas être éliminé de force ; il faudrait une intervention manuelle ou un fencing. **Le quorum et le fencing répondent à des problématiques complémentaires : le QDevice ne remplace pas STONITH.**

**Décision :** je n'ai pas configuré de faux dispositif de fencing. `stonith-enabled` reste `false`. En production, l'étape suivante est un agent de fencing hyperviseur testé (arrêt forcé d'un nœud) + qdevice sur un hôte/site séparé.

## 6. Limites de la solution

- **`adm` (qnetd) est un point unique pour l'arbitrage** : il est sur le même hôte Proxmox que les conteneurs du lab. La perte simultanée du QDevice et du lien Corosync **n'a pas été testée**. Le comportement dépendrait de l'état du quorum, de la disponibilité des votes et des règles de gestion du cluster ; cette situation nécessite des essais complémentaires avant de conclure sur la disponibilité ou la sécurité du service. En production : placer qnetd sur une troisième machine/site indépendant.
- **Pas de fencing** : le qdevice + `no-quorum-policy=stop` réduisent le risque dans le **scénario de partition réseau testé**, mais ne remplacent pas un fencing contre un nœud figé qui garderait le quorum. Le quorum et le fencing sont complémentaires. La haute disponibilité complète demande un fencing testé.
- **Périmètre des tests** : la partition simulée coupe l'UDP 5405 entre n1 et n2 ; le trafic qdevice (TCP 5403 vers `adm`) reste joignable, ce qui est le cas d'usage visé (l'arbitre hors de la partition). Les résultats ne prouvent pas la résistance à tous les scénarios de défaillance (perte simultanée de l'arbitre et d'un nœud, nœud bloqué conservant des ressources actives). Un test de panne de `adm` n'a pas été fait.
- **Effet de bord** : l'installation de paquets (`corosync-qdevice`, `pcs`, `corosync-qnetd`) a déclenché les déclencheurs de template « Linux: Number of installed packages has been changed » et « /etc/passwd has been changed » (13:06–13:08 UTC) ; les événements ont été fermés/acknowledgés via l'API après vérification et le lab est revenu à 0 problème actif.
- **Captures :** aucune capture d'écran de `pcs quorum status` n'a été prise ; les preuves sont les sorties horodatées dans `travail/preuves/bonus4-partition.txt` et `bonus4-qdevice.txt`. Des captures Zabbix du dashboard 414 et de la dépendance disque ont été ajoutées pour les bonus 1 à 3 (`captures/08` et `09`).
