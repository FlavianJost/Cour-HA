# Projet noté J4-J5 — Mettre OréadeTrack en exploitation

**Auteur :** Flavian Jost
**Rendu :** 17 décembre 2026 (version corrigée après revue)
**Dépôt distant privé :** `https://github.com/FlavianJost/oreade-infra-jost-flavian` (branche `main`, poussé le 17/12/2026 ; l'invitation du formateur reste à faire avec son identifiant GitHub, non présent dans les fichiers du projet)
**Lab :** 3 conteneurs LXC Debian 12 — `adm` 10.0.10.61, `n1` 10.0.10.62, `n2` 10.0.10.63, VIP 10.0.10.240.
**Écart avec l'énoncé :** l'énoncé utilise le plan `192.168.56.x`. Le lab réel utilise `10.0.10.x`. Tous les documents, commandes et preuves sont adaptés au vrai lab. Les heures sont en UTC (PC local = UTC+1).
**Note sur les dates :** les fiches TP5 (`tp5-*.md`) portent la date du **18/12/2026** (consigne de rendu). Le journal brut `tp4-alerts.log` est conservé tel quel avec ses horodatages d'origine (preuve brute non réécrite).

Toutes les données de ce rendu sont réelles. Elles ont été produites sur le lab, avec des sorties de commandes conservées et un fichier `alerts.log` rempli par Zabbix. Aucune capture, mesure ou sortie n'a été inventée.

---

## 1. Ce que j'ai construit

- **Un serveur Zabbix 7.0.32 sur `adm`**, hors du cluster : MariaDB, serveur Zabbix, frontend nginx sur `http://10.0.10.61:8080`, agent local.
- **Un rôle Ansible `roles/monitoring/`** déployé sur n1 et n2 : agent Zabbix 2, clés maison `cluster.nodes.online` et `cluster.vip.local`, sudoers minimal pour `pcs status`. Passage `site.yml` : `changed=0` sur n1 et n2.
- **Un rôle Ansible `roles/zabbix_config/`** (bonus 3) : configure Zabbix par l'API (groupe, hôtes, items, scénario web, déclencheurs) de façon idempotente ; mot de passe Admin dans le vault chiffré.
- **11 déclencheurs OreadeTrack** : VIP indisponible, cluster dégradé, anomalie de portage de la VIP (nom historique « split-brain suspecté »), agent n1 injoignable, agent n2 injoignable, bascule de la VIP, page lente (contrôle conçu 4.1), et **4 déclencheurs disque** (Warning 80 % et High 90 % sur n1 et n2 — bonus 1).
- **Dépendances disque corrigées :** le Warning dépend du High du même nœud ; le High n'a aucune dépendance. Le High n'est jamais bloqué par le Warning ; le Warning est masqué quand le High est en problème.
- **Un item calculé « nœud actif »** (`oreade.active.node`, 1 = n1, 2 = n2) et l'historique des bascules dans Zabbix (bonus 2).
- **Un qdevice Corosync** (`corosync-qnetd` sur `adm`, `corosync-qdevice` sur n1/n2) + `no-quorum-policy=stop` : dans le scénario de partition réseau testé, seul le nœud avec le quorum garde les ressources (bonus 4).
- **Une alerte de bout en bout réelle** : Zabbix écrit `PROBLEME` puis `RESOLU` dans `/var/log/zabbix/alerts.log`.
- **Un runbook d'astreinte** : une fiche courte en six parties par déclencheur + une fiche « écart de version » (`projet-runbook.md`).
- **Trois incidents reproduits et diagnostiqués de bout en bout** : ORE-2041, ORE-2042, ORE-2043, avec fiches en 7 étapes et post-mortem d'ORE-2042.

---

## 2. Mon parcours avant ce projet

### Zabbix en stage et en perso

Pendant mon stage, j'ai utilisé Zabbix pour superviser des serveurs : installation et configuration de l'agent, déclaration des hôtes, création de modèles et de déclencheurs, lecture des alertes au quotidien. En perso, j'ai aussi monté mon propre Zabbix pour surveiller mes machines : hôtes, métriques système, déclencheurs et notifications. J'en ai gardé des réflexes utiles ici :

- superviser **le service vu par l'utilisateur** (la VIP, le port 80, le temps de réponse), pas seulement l'hôte ;
- écrire une alerte **actionnable**, avec un nom clair et un runbook ;
- vérifier que l'agent remonte vraiment : `agent.ping`, `nodata`, clés maison ;
- surveiller **l'état de la redondance** (qui porte la VIP, combien de nœuds sont vus), pas seulement « la machine répond » ;
- préférer les items et modèles existants (items disque du modèle Linux) plutôt que de recréer des doublons.

Ces réflexes m'ont aidé à concevoir les clés `cluster.nodes.online` et `cluster.vip.local`, le déclencheur `cluster.vip.local(n1) + cluster.vip.local(n2) <> 1` et l'item calculé `oreade.active.node`.

### Ansible en formation Kubernetes

Pendant ma petite formation sur Kubernetes, j'ai pratiqué Ansible : inventaire, rôles, variables par défaut, templates Jinja, handlers et playbooks idempotents avec `--check`. J'ai réutilisé ces réflexes ici :

- des **rôles dédiés** : `monitoring` (agents), `zabbix_config` (supervision par API) ;
- des **templates** pour `zabbix_agent2.conf`, `oreade-cluster.conf` et sudoers, chaque fichier portant la mention « géré par Ansible » ;
- des **handlers** pour redémarrer l'agent seulement quand un fichier change ;
- la **conformité** : `ansible-playbook site.yml --check --diff` sert aussi d'outil de diagnostic (c'est lui qui a prouvé la dérive d'ORE-2043 et testé le rôle `zabbix_config`) ;
- l'**idempotence** : le second passage donne `changed=0`. En mode `--check`, j'ai trouvé puis corrigé un défaut du rôle `monitoring` (téléchargement du dépôt signalé `changed` à tort, commit `57b4ead`).

---

## 3. Architecture supervisée

```
                 +---------------------------+
                 |  adm  10.0.10.61          |
                 |  Zabbix 7.0 (serveur,     |
                 |  MariaDB, frontend :8080) |
                 |  agent Zabbix 2           |
                 |  corosync-qnetd (arbitre) |
                 +------+------+-------------+
         check TCP VIP |      | agents Zabbix (10050) + clés cluster
                        |      |
             +----------v---+  +------------+----------+
             | VIP 10.0.10.240 (HTTP/80, /health)     |
             +----------+----------------+-----------+
                        |                |
           +------------v----+     +-----v-----------+
           | n1 10.0.10.62   |     | n2 10.0.10.63   |
           | agent Zabbix 2  |     | agent Zabbix 2  |
           | nginx + VIP     |     | (secours)       |
           | corosync-qdevice|     | corosync-qdevice|
           +-----------------+     +-----------------+
             Corosync/Pacemaker (cluster oreade-ha, lien UDP 5405, 3 votes dont QDevice, quorum 2)
```

- La supervision est **externe au cluster** : elle tourne sur `adm`. Si n1 tombe, `adm` continue de voir et d'alerter.
- `adm` combine trois points de vue : le client (VIP TCP 80, scénario web), chaque nœud (agent Zabbix + clés cluster), et le cluster (vu par chaque nœud via `pcs status`).
- L'alerte part par un **média script** (`notify-file.sh`) dans `/var/log/zabbix/alerts.log`, vers l'utilisateur `astreinte` du groupe « Oreade - Astreinte ».

---

## 4. Items et déclencheurs réels

### Items

| ID | Hôte | Item / clé | Intervalle |
|---|---|---|---|
| 50960 | adm | `net.tcp.service[http,10.0.10.240,80]` — VIP joignable (TCP 80) | 30 s |
| 50965 | adm | `web.test.time[oreade_health,health,resp]` — temps de réponse `/health` | 30 s |
| 50967 / 50968 | n1 | `cluster.nodes.online` / `cluster.vip.local` | 30 s |
| 50969 / 50970 | n2 | `cluster.nodes.online` / `cluster.vip.local` | 30 s |
| 51028 | adm | `oreade.active.node` — nœud actif (1 = n1, 2 = n2), calculé | 30 s |
| 50975 / 50991 | n1 / n2 | `vfs.fs.dependent.size[/,pused]` — % disque utilisé sur `/` (modèle Linux) | 1 min (dépendant) |

Le scénario web `oreade_health` (id 1) fait un GET `http://10.0.10.240/health`, attend le code 200 et le texte `ok`.

**Limite de `oreade.active.node` :** `params = 2-last(/n1/cluster.vip.local)`. L'item identifie correctement le nœud actif lorsque la VIP est portée par un seul nœud. En situation anormale (aucun porteur ou double portage), sa valeur ne permet plus d'identifier fiablement le porteur réel.

### Déclencheurs

| ID | Déclencheur | Sévérité | Expression / dépendance |
|---|---|---|---|
| 25307 | OreadeTrack - VIP indisponible | Disaster | `last(/adm/net.tcp.service[http,10.0.10.240,80])=0` |
| 25308 | OreadeTrack - cluster degrade | High | `min(/n1/cluster.nodes.online,3m)<2 or min(/n2/cluster.nodes.online,3m)<2` — au moins une mesure de la fenêtre de 3 min indique moins de 2 nœuds en ligne (ce n'est pas une durée de panne) |
| 25309 | OreadeTrack - split-brain suspecte | Disaster | `last(/n1/cluster.vip.local)+last(/n2/cluster.vip.local)<>1` — détecte les anomalies de portage : somme 2 = double portage (split-brain possible), somme 0 = aucun porteur |
| 25310 | OreadeTrack - agent n1 injoignable | High | `nodata(/n1/agent.ping,3m)=1` |
| 25311 | OreadeTrack - agent n2 injoignable | High | `nodata(/n2/agent.ping,3m)=1` |
| 25312 | OreadeTrack - page lente (temps de reponse > 1 s) | Average | `min(/adm/web.test.time[oreade_health,health,resp],1m)>1` — toutes les mesures de la fenêtre d'1 min dépassent 1 s (minimum > 1 s, pas une moyenne) |
| 25318 | OreadeTrack - bascule de la VIP | Warning | `last(/n2/cluster.vip.local)=1 and last(/n1/cluster.vip.local)=0` ; dépend de 25307 et 25309 |
| 25345 | OreadeTrack - disque n1 presque plein (> 80 %) | Warning | `last(/n1/vfs.fs.dependent.size[/,pused])>80` ; **dépend de 25346 (High n1)** |
| 25346 | OreadeTrack - disque n1 plein (> 90 %) | High | `last(/n1/vfs.fs.dependent.size[/,pused])>90` ; **aucune dépendance** |
| 25347 | OreadeTrack - disque n2 presque plein (> 80 %) | Warning | `last(/n2/vfs.fs.dependent.size[/,pused])>80` ; **dépend de 25348 (High n2)** |
| 25348 | OreadeTrack - disque n2 plein (> 90 %) | High | `last(/n2/vfs.fs.dependent.size[/,pused])>90` ; **aucune dépendance** |

**Choix de dépendance disque :** le Warning dépend du High correspondant. Quand l'utilisation dépasse 90 %, le High est prioritaire et n'est pas bloqué ; le Warning est masqué (réduction des notifications redondantes). Un déclencheur dépendant peut être empêché de changer d'état lorsque son parent est en problème.

**Nom du déclencheur split-brain :** le nom historique est conservé pour ne pas casser la correspondance avec les journaux ; l'explication exacte (double portage ou absence de VIP) est dans `tp4-reponses.md` et le runbook.

Le tableau de bord **« Oreade - Exploitation »** (id **414**) contient 11 widgets : problèmes, 4 valeurs clés, graphes porteur VIP n1/n2, graphique disque n1/n2, nœud actif, disque n1 (%), disque n2 (%).

---

## 5. Preuves réelles et résultats

| Test réel | Heure (UTC) | Résultat observé | Preuve |
|---|---|---|---|
| Test de bout en bout : `pcs resource disable oreade_web` puis `enable` | 10:50:31 → 10:53:28 | PROBLEME VIP indisponible 10:50:53, anomaly de portage 10:50:58, RESOLU 10:53:20 / 10:53:28 | `tp4-alerts.log`, captures 04 et 05 |
| Contrôle conçu « page lente » : `tc netem delay 1500ms` sur n1 | 10:55:14 → 10:57:29 | curl à 3,04 s ; alerte Average 10:56:04 (valeur 3 s) ; RESOLU 10:57:31 ; curl 0,040 s | `projet-controle.md`, `tp4-alerts.log`, capture 06 |
| Bonus « bascule de la VIP » : `pcs resource move oreade_web n2` | 10:59:41 → 11:02:00 | bascule Started n2, alerte Warning 11:00:00, retour n1, RESOLU 11:02:00 | `tp4-alerts.log`, capture 07 |
| **ORE-2041** : règle nft `tcp/80 drop` sur n1 | 11:05:03 → 11:07:19 | curl VIP code 000 ; Zabbix PROBLEME VIP indisponible 11:05:23 (20 s après) ; correction par suppression de la règle ; RESOLU 11:07:20 ; curl 200 | `tp5-ORE-2041.md` |
| **ORE-2042** : blocage UDP 5405 (Corosync) sur n1 et n2 | 11:10:03 → 11:18:15 | les 2 nœuds portent la VIP ; cluster dégradé 11:10:27, split-brain 11:10:30 ; double portage corrigé à partir de 11:15:03 (alerte résolue 11:15:30) ; retour sain 11:18:15 ; 0 problème à 11:22:01 | `tp5-ORE-2042.md`, `tp5-postmortem-ORE-2042.md` |
| **ORE-2043** : `index.html` de n2 passé à la main en version 1.0 | 11:24:05 → 11:37:37 | VIP basculée sur n2 : page `version 1.0` avec en-tête `X-App-Version: 1.1` ; `--check --diff` montre le seul écart sur n2 ; Ansible corrige ; `--check` propre (`changed=0` partout) | `tp5-ORE-2043.md` |
| **Bonus 1** : déclencheur disque n1 (seuil temporairement abaissé 80 % → 20 %) | 12:39:05 → 12:40:34 | PROBLEME Warning `disque n1 presque plein` 12:39:34 ; seuil remis à 80 % ; RESOLU 12:40:34 (1 min) ; disque réel ≈ 29 % — preuve historique de la chaîne d'alerte, pas une saturation réelle | `bonus-1-disque.md`, `tp4-alerts.log` |
| **Bonus 1 (dépendances corrigées)** : seuils n1 temporairement ajustés | 14:18:34 → 14:20:34 | High n1 (seuil > 20 %) événement 174 à 14:18:34, non bloqué ; Warning n1 (seuil > 10 %) reste `value=0`, aucun événement tant que High est actif ; High remis > 90 % → RESOLU 14:19:34 (évén. 175) et Warning PROBLEME 14:19:34 (évén. 176) ; Warning remis > 80 % → RESOLU 14:20:34 (évén. 177) ; 0 problème actif, Ansible `--check` `changed=0` | `bonus-1-disque.md`, capture 09 |
| **Bonus 2** : bascule n1 → n2 → n1 | 12:41:16 → 12:43:00 | Started n2 ; problème `bascule de la VIP` 12:41:30 (événement 139) ; `oreade.active.node` 1 → 2 → 1 ; RESOLU 12:43:00 (événement 143) ; historique conservé | `bonus-2-bascule.md` |
| **Bonus 3** : rôle `zabbix_config` | 17/12 | `site.yml` → `RESULT changed=0` ; dérive priorité 25345 → `--check` `changed=1` (détectée) ; `site.yml` corrige (`changed=1`) ; `--check` final `changed=0` ; après correction des dépendances : `RESULT changed=12` (dont 4 dépendances disque + commentaires/description), puis `--check` `RESULT changed=0` partout | `bonus-3-ansible-api.md` |
| **Bonus 4** : qdevice + `no-quorum-policy=stop`, partition UDP 5405 | 13:09:37 → 13:16:16 | n1 quorate 2/3 votes, VIP et nginx Started n1 ; n2 `partition WITHOUT quorum`, `Stopped`, nginx inactive, VIP 0 ; client 200 ; retour sain 13:15:23/13:15:49 | `bonus-4-qdevice.md` |

Après tous les tests, le lab est revenu à l'état sain : 2 nœuds Online, groupe `oreade_web` Started n1, `curl http://10.0.10.240/health` → `ok` (code 200), aucune règle nftables de test, aucune contrainte de test, **0 problème actif** dans Zabbix, `ansible-playbook site.yml --check` : `changed=0` partout (n1, n2, localhost).

---

## 6. Contenu du rendu

| Fichier | Contenu |
|---|---|
| `README.md` | Ce rapport. |
| `tp4-install.txt` | Installation du serveur Zabbix sur adm : ports, journal, comptage des tables. |
| `tp4-agents.txt` | Les quatre `zabbix_get`, le `git log --oneline`, la preuve `changed=0`. |
| `tp4-alerts.log` | Copie brute de `/var/log/zabbix/alerts.log` (journal non réécrit). |
| `tp4-reponses.md` | Les deux situations du déclencheur 25309 ; `enabled` de l'agent contre `enabled` de nginx. |
| `projet-controle.md` | Le contrôle conçu (page lente) : question, item, déclencheur, preuve, faux positifs. |
| `projet-runbook.md` | Runbook d'astreinte : fiches courtes en six parties + fiche écart de version. |
| `tp5-ORE-2041.md` | Fiche incident : site en panne, cluster vert (nftables sur n1). |
| `tp5-ORE-2042.md` | Fiche incident : split-brain (partition Corosync), configuration historique. |
| `tp5-ORE-2043.md` | Fiche incident : dérive de version sur n2, corrigée par Ansible. |
| `tp5-postmortem-ORE-2042.md` | Post-mortem d'ORE-2042 en 8 sections. |
| `bonus.md` | Synthèse des 4 bonus + limites. |
| `bonus-1-disque.md` | Bonus 1 : surveillance disque, dépendances Warning → High, test réel. |
| `bonus-2-bascule.md` | Bonus 2 : nœud actif, bascule n1 → n2, événement, historique, dashboard. |
| `bonus-3-ansible-api.md` | Bonus 3 : rôle Ansible `zabbix_config`, API, idempotence prouvée. |
| `bonus-4-qdevice.md` | Bonus 4 : qdevice, règle de quorum, fencing étudié, comparaison avant/après, limites. |
| `captures/` | 8 captures Zabbix réelles (dont dashboard 414 et dépendance disque). |
| `oreade-infra/` | Le dépôt Ansible (rôles `web`, `monitoring`, `zabbix_config`, `site.yml`, `collecter-rendu.sh`). |
| `config/` | Configurations du lab et état du cluster, produits par `collecter-rendu.sh`. |
| `livraison/projet-jost-flavian.zip` | Archive du dépôt, sans `.git`. |

**Captures disponibles :** `01-dashboard-oreade-exploitation.png` (tableau de bord avant les bonus 1 et 2), `03-hotes-zbx-vert.png`, `04-dashboard-pendant-panne.png`, `05-problemes-pendant-panne.png`, `06-probleme-page-lente.png`, `07-dashboard-bascule-vip-n2.png`, `08-dashboard-414-bonus.png` (dashboard final avec graphique disque, nœud actif et valeurs disque), `09-dependance-disque-zabbix.png` (fiche du trigger 25345 montrant la dépendance vers le High n1 dans Zabbix). **Aucune capture du résultat `pcs quorum status`** n'a été prise ; ces preuves sont des sorties horodatées.

---

## 7. État de validation du projet

**Ce qui est testé et prouvé sur le lab :**
- Installation Zabbix 7.0.32, agents sur n1/n2, clés maison, scénario web, 11 déclencheurs, dashboard 414.
- Chaîne d'alerte réelle de bout en bout (journal `alerts.log`) : VIP indisponible, page lente, bascule, disque n1 (test à seuil abaissé), dépendances Warning → High, split-brain historique, cluster dégradé.
- Incidents ORE-2041, ORE-2042, ORE-2043 reproduits, diagnostiqués et rétablis.
- Rôle `zabbix_config` idempotent : `changed=0` après correction, dérive détectée en `--check` ; rôle `monitoring` idempotent aussi.
- QDevice opérationnel (3 votes, quorum 2) et `no-quorum-policy=stop` ; test de partition réseau UDP 5405 : un seul porteur des ressources.
- Ansible `--check` final : `changed=0` sur localhost, n1 et n2 ; 0 problème actif dans Zabbix.

**Ce qui reste limité au laboratoire :**
- Les incidents ont été provoqués par moi-même (pas de panne réelle du formateur dans cette session) ; les tests disque utilisent des seuils temporairement abaissés, pas un remplissage réel à 90 %.
- Les nœuds sont des conteneurs LXC : **pas de fencing opérationnel** (`stonith-enabled: false`, aucun watchdog). Le quorum et le fencing répondent à des problématiques complémentaires : le QDevice ne remplace pas STONITH.
- Le QDevice (`adm`) est sur le même hôte Proxmox que le cluster : point unique d'arbitrage ; la perte simultanée de l'arbitre et du lien Corosync **n'a pas été testée**. Les résultats ne prouvent que le scénario de partition testé, pas la résistance à tous les modes de panne (perte simultanée arbitre + nœud, nœud bloqué gardant ses ressources).
- `oreade.active.node` est fiable seulement quand un seul nœud porte la VIP ; en double portage ou absence de VIP, la valeur peut être trompeuse.
- Le déclencheur 25308 (`min(...,3m)<2`) signale qu'au moins une mesure de la fenêtre de 3 minutes indique moins de 2 nœuds ; ce n'est pas une durée de dégradation.
- Le contrôle « page lente » repose sur `min(...,1m)>1` : une mesure rapide dans la fenêtre peut empêcher la détection d'un ralentissement intermittent.
- Pas de contrôle Zabbix sur la version réellement servie ; pas de capture visuelle de `pcs quorum status`.
- Le rôle `zabbix_config` ne gère ni le tableau de bord ni l'action d'alerte (configurés par les scripts d'API) ; la couverture du mode `--check` pour les autres tâches du playbook reste à considérer.

**Ce qui manque pour une mise en production :**
- Un système de fencing testé (agent hyperviseur type `fence_pve`/`fence_virsh`) et un arbitre QDevice sur une machine ou un site indépendant.
- Des tests de panne complémentaires : perte de `adm`/arbitre, nœud figé, perte simultanée arbitre + nœud, nettoyage industrialisé des règles réseau de test.
- Un contrôle de version servie (comparer le contenu/version à la version attendue) et un contrôle de disponibilité vu de l'extérieur type dead-man switch.
- Le nettoyage des événements de template non liés à OreadeTrack (paquets/passwd) et la revue des seuils/notifications en conditions réelles.
- Inviter le formateur (accès lecture) sur le dépôt GitHub privé `https://github.com/FlavianJost/oreade-infra-jost-flavian` : l'identifiant GitHub du formateur est donné en séance et n'est pas présent dans les fichiers du projet.

Aucun secret n'est dans le dépôt : les mots de passe restent sur `adm` (hors dépôt) et les scripts d'API qui les contiennent restent dans `travail/`, pas dans `oreade-infra/`. Le mot de passe Admin utilisé par le rôle Ansible est chiffré dans `group_vars/cluster_vault.yml` (vault).

---

## 8. Ce que ce projet m'a appris

- Une supervision utile combine **plusieurs points de vue** : le client (VIP, temps de réponse), chaque nœud (agent, clés cluster) et le cluster (quorum, porteur).
- Un `curl` qui répond 200 ne prouve pas que le service est sain : en split-brain, un seul MAC répond et le client ne voit rien. C'est le croisement des données Zabbix qui a révélé l'anomalie (2 porteurs de VIP).
- Un cluster à 2 nœuds avec `two_node: 1` n'a **pas** de majorité possible en cas de partition : le qdevice apporte le vote tiers, et `no-quorum-policy=stop` est indispensable pour que le nœud sans quorum arrête réellement les ressources.
- Le diagnostic par bissection (client → cluster → quorum → réseau → service → conformité) permet de ne pas redémarrer « pour voir » et de corriger la plus petite chose possible.
- Ansible est aussi un outil de **preuve** : `--check --diff` a montré la dérive d'ORE-2043, un défaut d'idempotence de mon rôle `monitoring`, et permis de tester le rôle `zabbix_config` par une dérive volontaire.
- L'automatisation par API demande de la rigueur : lire avant d'écrire, comparer, ne changer que ce qui diffère — et protéger les secrets (vault, `no_log`, fichiers temporaires supprimés).
