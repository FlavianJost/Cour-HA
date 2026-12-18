# Bonus 2 — Détection automatique des bascules

**Objectif :** savoir quand le service change de nœud, garder l'historique et afficher le nœud actif sur le tableau de bord.
**Statut :** réalisé et testé en réel le 17/12/2026 (heures UTC).

## 1. Ce qui a été fait

- **Identifier le nœud qui porte la VIP :**
  - clé maison `cluster.vip.local` sur n1 (item 50968) et n2 (item 50970) : 1 si le nœud porte 10.0.10.240, 0 sinon (intervalle 30 s) ;
  - widgets dashboard « Porteur VIP n1 » et « Porteur VIP n2 » et graphes « Porteur VIP n1/n2 dans le temps ».
- **Détecter le passage du service sur n2 :** déclencheur **25318** `OreadeTrack - bascule de la VIP`, sévérité Warning (2) :
  `last(/n2/cluster.vip.local)=1 and last(/n1/cluster.vip.local)=0`.
  Cette expression identifie surtout la situation où **n2 porte seul la VIP** : le déclencheur signale le passage du service sur n2. Le retour sur n1 entraîne la résolution du problème, **sans créer un nouvel événement PROBLÈME spécifique au retour**. Il dépend de « VIP indisponible » (25307) et « split-brain suspecté » (25309) : si la VIP est perdue ou portée deux fois, ce sont ces alertes plus graves qui parlent. Le déclencheur est géré par le rôle Ansible `zabbix_config`.
- **Nœud actif sur le dashboard :** item calculé **51028** `oreade.active.node` sur `adm` (type Calculated, 30 s, historique **90 jours**) :
  `params = 2-last(/n1/cluster.vip.local)` → **1 = n1, 2 = n2**.
  **Limite :** la valeur 1 ou 2 est fiable uniquement lorsque la VIP est portée par exactement un nœud. En situation de double portage ou d'absence de VIP, le résultat peut être trompeur et ne permet plus d'identifier fiablement le porteur réel (la formule ne lit que `cluster.vip.local` de n1). Cette précision figure aussi dans la description de l'item dans Zabbix.
  Widget **« Noeud actif (1 = n1, 2 = n2) »** ajouté au tableau de bord « Oreade - Exploitation » (id 414), visible dans `captures/08-dashboard-414-bonus.png`.
- **Événement Zabbix et historique :** chaque bascule vers n2 produit un événement PROBLEME puis RESOLU (alertes dans `/var/log/zabbix/alerts.log`) et reste dans l'historique des événements Zabbix (`event.get` sur l'objet trigger 25318 ; visible dans *Monitoring → Problems*). L'historique du nœud actif et des porteurs est conservé dans les données Zabbix (90 jours pour `oreade.active.node`).

## 2. Preuve réelle (bascule n1 → n2 → n1)

| Heure UTC | Événement réel | Source |
|---|---|---|
| 12:40:50 | Avant : `oreade.active.node = 1`, `cluster.vip.local` n1 = 1, n2 = 0 | `travail/preuves/bonus2-test.txt` |
| 12:41:16 | `pcs resource move oreade_web n2` : `oreade_vip` et `oreade_nginx` **Started n2**, 2 nœuds Online | `bonus2-test.txt` |
| 12:41:28 → 12:41:30 | Bref « split-brain suspecté » (2 s) pendant le déplacement de la VIP, puis **PROBLEME Warning `OreadeTrack - bascule de la VIP`** (événement 139), alerte écrite à 12:41:30 (hôte n2, valeur porteur n2 = 1) | `alerts.log` |
| 12:41:29 | API : problème « bascule de la VIP » actif (événement 139) ; **`oreade.active.node = 2`** | `bonus2-test.txt` |
| 12:42:27 | `pcs resource move oreade_web n1` puis `pcs resource clear oreade_web` : `Started n1`, aucune contrainte (`pcs constraint --full` vide) | `bonus2-test.txt` |
| 12:42:58 → 12:43:00 | Bref « split-brain suspecté » (2 s) au retour, puis **RESOLU `bascule de la VIP` à 12:43:00** (durée 1 min 30 s) | `alerts.log` |
| 12:43:04 | API : 0 problème de bascule actif ; **`oreade.active.node = 1`** | `bonus2-test.txt` |

**Historique des bascules conservé dans Zabbix** (extrait réel `event.get`, trigger 25318) :

| ID événement | Date et heure UTC | Valeur | Sens |
|---|---|---|---|
| 143 | 2026-12-17 12:43:00 | 0 | retour à n1 (résolution, sans nouvel événement PROBLEME dédié) |
| 139 | 2026-12-17 12:41:30 | 1 | **bascule n1 → n2 (test bonus 2)** |
| 133 | 2026-12-17 11:38:30 | 0 | retour n1 (ORE-2043) |
| 128 | 2026-12-17 11:27:00 | 1 | bascule n1 → n2 (ORE-2043) |
| 111 | 2026-12-17 11:02:00 | 0 | retour n1 (bonus bascule TP4) |
| 107 | 2026-12-17 11:00:00 | 1 | bascule n1 → n2 (bonus bascule TP4) |

## 3. Limites

- Le widget affiche un nombre (1 ou 2) et non un libellé « n1 »/« n2 » ; le titre du widget donne la correspondance.
- **Fiabilité de `oreade.active.node` :** fiable seulement si la VIP est portée par un seul nœud ; en double portage (somme 2) ou absence de VIP (somme 0), la valeur peut être trompeuse.
- Pendant une bascule volontaire, le bref « split-brain suspecté » de 2 s (transition) apparaît encore dans `alerts.log` ; il se résout tout seul. Le déclencheur de bascule, lui, reste propre.
- La bascule n'est détectée que si la VIP est **portée par n2** (sens n1 → n2). Le retour sur n1 résout l'événement existant, mais aucun nouvel événement PROBLÈME n'est créé pour le sens n2 → n1.
