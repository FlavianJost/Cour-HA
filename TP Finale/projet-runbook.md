# Runbook d'astreinte — OréadeTrack

**Lab réel :** `adm` 10.0.10.61 (Zabbix, qnetd), `n1` 10.0.10.62, `n2` 10.0.10.63, VIP **10.0.10.240**, cluster `oreade-ha` (Corosync + Pacemaker, groupe `oreade_web` = `oreade_vip` + `oreade_nginx`).
**Accès :** `ssh root@10.0.10.61` (adm), `ssh root@10.0.10.62` (n1), `ssh root@10.0.10.63` (n2).
**Zabbix :** `http://10.0.10.61:8080` → *Monitoring → Problems* et *Latest data*.
**Journal des alertes :** `/var/log/zabbix/alerts.log` sur `adm`.
**Conformité Ansible :** sur `adm` : `runuser -u oreade -- bash -lc 'cd ~/oreade-infra && ansible-playbook site.yml --check --diff'` (ajouter `--limit n1` ou `--limit n2` pour un seul nœud). Pour appliquer : même commande sans `--check --diff`.

**Règle générale :** on mesure avant d'agir. On change une seule chose à la fois. On ne redémarre jamais une VM « pour voir ». Toute action est notée avec son heure (`date -u`).

**Protection actuelle du cluster (depuis le bonus 4) :**
- QDevice Corosync : `corosync-qnetd` sur `adm`, `corosync-qdevice` sur n1/n2. **3 votes attendus, quorum à 2** (n1 + n2 + QDevice).
- Politique **`no-quorum-policy=stop`** : un nœud sans quorum arrête `oreade_vip` et `oreade_nginx`.
- **`two_node: 1` a été retiré** de `corosync.conf` (incompatible avec le QDevice).
- **Fencing désactivé** (`stonith-enabled: false`, aucun watchdog dans le LXC). Le quorum et le fencing sont complémentaires : le QDevice ne remplace pas STONITH.
- **Avant toute intervention :** vérifier le quorum sur les deux nœuds avec `pcs quorum status` et `pcs status`. Ne pas retirer le QDevice ni remettre `no-quorum-policy=ignore`.

---

## Fiche 1 — VIP indisponible (Disaster)

**1. Signification :** plus personne ne répond en HTTP sur 10.0.10.240:80. Le test TCP depuis `adm` échoue.
**2. Impact :** service coupé pour tous les utilisateurs (`curl` code 000 ou timeout).
**3. Vérifications immédiates :**
1. `curl -s -m 3 -o /dev/null -w "%{http_code} %{time_total}s\n" http://10.0.10.240/health` → attendu `200`.
2. Sur n1 et n2 : `pcs status` et `pcs quorum status` → attendu 2 nœuds Online, quorum 2/3, `oreade_vip`/`oreade_nginx` Started sur un seul nœud.
3. Sur le porteur : `systemctl is-active nginx`, `ss -lntp | grep ':80 '`, `curl -s -m 2 http://127.0.0.1/health` → `active`, `LISTEN`, `ok`.
4. Sur n1 et n2 : `nft list ruleset` et `tc qdisc show dev eth0` → aucune règle `drop` sur le port 80, pas de `netem`.
5. ARP sur `adm` : `ip neigh show 10.0.10.240` → un seul MAC.
6. Conformité : `ansible-playbook site.yml --check --diff` → `changed=0`.
**4. Actions autorisées :** supprimer une règle nft fautive identifiée (noter handle et heure) ; retirer un `tc qdisc` de test identifié ; si `oreade_web` a été désactivé pour maintenance, `pcs resource enable oreade_web` après vérification de `alerts.log`.
**5. Interdit :** redémarrer une VM ou les deux ; `systemctl restart nginx` à la main ; `nft flush ruleset` sans avoir listé les règles ; redémarrer Corosync/Pacemaker.
**6. Escalade :** si pas de retour à 200 en **10 minutes** ou si `pcs status` montre une erreur : référent infrastructure, avec `pcs status`, `pcs quorum status` et les 10 dernières lignes de `alerts.log`.

---

## Fiche 2 — Cluster dégradé (High)

**1. Signification :** `min(/n1/cluster.nodes.online,3m)<2 or min(/n2/cluster.nodes.online,3m)<2`. Cela signifie qu'**au moins une mesure de la fenêtre de trois minutes indique moins de deux nœuds en ligne** (le minimum est inférieur à 2). Ce n'est pas une durée de panne de trois minutes ; la fenêtre peut contenir une seule mesure basse. Causes possibles : nœud arrêté, lien Corosync coupé, vue partielle de Pacemaker.
**2. Impact :** aucun tant que le porteur répond ; service coupé si le seul nœud restant tombe. Redondance non assurée.
**3. Vérifications immédiates :**
1. `curl` VIP `/health` → attendu `200`.
2. Sur n1 et n2 : `pcs status` et `pcs quorum status` → `Online: [ n1 n2 ]`, `Quorate: Yes`, 2 votes sur 3, `oreade_web Started n1`. Si un seul nœud est Online, noter lequel et le DC. Si `partition WITHOUT quorum` ou `OFFLINE`: voir fiche split-brain.
3. `corosync-cfgtool -s` sur les deux : `nodeid 1/2: connected` attendu ; `disconnected` = lien coupé.
4. `systemctl is-active corosync pacemaker`, `journalctl -u corosync -n 30 --no-pager`, `nft list ruleset`, `tc qdisc show dev eth0`, `ping -c 2` entre n1 et n2.
5. Configuration : `grep -nE 'two_node|device|host' /etc/corosync/corosync.conf` → la configuration actuelle utilise un QDevice Corosync (`device { model: net … host: 10.0.10.61 }`), trois votes attendus, deux nécessaires pour le quorum ; **`two_node: 1` n'est plus présent** (il a été retiré lors du bonus 4).
**4. Actions autorisées :** retirer une règle nft de test identifiée (blocage UDP 5405) ; laisser un nœud en standby documenté ; `pcs node unstandby <nœud>` seulement si le standby est documenté.
**5. Interdit :** `pcs cluster stop --all` ; redémarrer les deux VM ; mettre le dernier nœud en standby ; relancer Corosync sur les deux nœuds en même temps.
**6. Escalade :** si les deux nœuds ne se voient pas reconnectés en **15 minutes**, ou si un nœud est OFFLINE sans maintenance : référent infrastructure. Si « split-brain suspecté » tombe en même temps, appliquer la fiche 3.

---

## Fiche 3 — Split-brain suspecté / anomalie de portage de la VIP (Disaster)

**1. Signification :** `last(/n1/cluster.vip.local)+last(/n2/cluster.vip.local)<>1`. Le déclencheur détecte **deux anomalies distinctes** :
- **somme = 2** : double attribution de la VIP (les deux nœuds la portent) — pouvant caractériser un split-brain ;
- **somme = 0** : absence totale de porteur — ce n'est pas automatiquement un split-brain (indisponibilité, ressource arrêtée, test).
Le nom historique « split-brain suspecté » est conservé pour la correspondance avec les journaux.
**2. Impact :** réponses incohérentes/alternées (double portage) ou service coupé (aucun porteur). Risque de contenus différents servis.
**3. Vérifications immédiates :**
1. **Quorum d'abord** sur n1 **et** n2 : `pcs quorum status` et `pcs status` → noter `Quorate`, le nombre de votes, `partition with quorum` ou `partition WITHOUT quorum`.
2. **Qui porte la VIP ?** sur n1 **et** n2 : `ip -4 -o addr show | grep 10.0.10.240` → attendu un seul porteur. Deux porteurs = double portage confirmé ; aucun = absence de porteur.
3. Lien Corosync : `corosync-cfgtool -s`, `journalctl -u corosync --since '-10 min' --no-pager | grep -E 'KNET|TOTEM|QUORUM'`.
4. Client (à ne pas croire seul) : `curl /health` et `ip neigh show 10.0.10.240` ; un 200 ne prouve rien.
5. Réseau : `nft list ruleset` et `tc qdisc show dev eth0` sur n1 et n2 → chercher un blocage UDP 5405 ou une latence de test.
**4. Actions autorisées (sans redémarrage de VM) :**
- **Si double portage confirmé** : isoler le nœud en trop (celui qui n'a pas le quorum ou qui n'était pas porteur avant l'incident) : `systemctl stop pacemaker`, attendre 2 s, `systemctl stop corosync`. Vérifier que la VIP a disparu de ce nœud et que l'autre répond.
- Retirer uniquement les règles de test identifiées sur les deux nœuds ; vérifier qu'il ne reste aucun `drop` de test.
- Remettre le nœud isolé : `systemctl start corosync`, attendre 4 s, `systemctl start pacemaker` ; vérifier `corosync-cfgtool -s` (`connected`), `pcs quorum status` (3 votes, quorate), `pcs status` (`Online: [ n1 n2 ]`, ressources Started sur un seul nœud).
- Vérifier : un seul porteur, `curl` 200, Zabbix 0 problème actif.
**5. Interdit :** redémarrer une VM ou le cluster entier ; laisser deux porteurs ; démarrer/arrêter Corosync sur les deux en même temps ; se fier au `curl` à 200 ; `pcs node standby` sur le porteur sain.
**6. Escalade :** si pas de retour à 2 nœuds Online et un seul porteur en **10 minutes** : référent infrastructure.

**Protection et limites actuelles :** le cluster dispose d'un QDevice et de `no-quorum-policy=stop`. Lors du test de partition réseau effectué, seul le nœud disposant du quorum a conservé les ressources (l'autre affichait `partition WITHOUT quorum`, `oreade_vip`/`oreade_nginx` Stopped, nginx inactive, VIP absente). En cas de perte du quorum, vérifier d'abord `pcs quorum status` avant toute intervention. **Le fencing reste désactivé** : c'est une limite importante de sécurité (un nœud figé qui garde le quorum ne peut pas être éliminé de force). Les scénarios de perte simultanée du QDevice et du lien Corosync n'ont pas été testés.

---

## Fiche 4 — Page lente (temps de réponse > 1 s) (Average)

**1. Signification :** `min(/adm/web.test.time[oreade_health,health,resp],1m)>1`. Le déclencheur signale que **le temps de réponse minimal observé dans la fenêtre d'une minute dépasse une seconde** (toutes les mesures de la fenêtre sont > 1 s). Ce n'est pas une moyenne : la moyenne est calculée par `avg()`. Le service est dégradé, pas coupé.
**2. Impact :** utilisateurs qui attendent, timeouts possibles, mauvaise image du service.
**3. Vérifications immédiates :**
1. Sur `adm` : trois `curl -s -m 5 -o /dev/null -w "code=%{http_code} temps=%{time_total}s\n" http://10.0.10.240/health` → attendu ~`200` et quelques ms (mesuré 0,22 ms au repos).
2. Zabbix : *Latest data*, item `Response time for step "health" of scenario "oreade_health"` (adm) → tendance et heure de début.
3. Sur le porteur : `curl http://127.0.0.1/health` → si rapide en local mais lent via la VIP, cause réseau ; si lent en local, cause nœud.
4. `tc qdisc show dev eth0` sur n1 et n2 → `netem delay` = latence de test. `nft list ruleset` → rien de suspect.
5. Système sur le porteur : `uptime`, `free -m`, `df -h`, `journalctl -p err --since '-15 min' --no-pager`.
6. Conformité : `ansible-playbook site.yml --check --diff` → `changed=0`.
**4. Actions autorisées :** retirer un `tc qdisc` de test identifié ; sinon observer 5 minutes, noter heure et mesures.
**5. Interdit :** redémarrer nginx/une VM « pour voir » ; supprimer toutes les règles nftables ; changer les seuils pendant l'incident.
**6. Escalade :** si la latence dure plus de **15 minutes**, dépasse 3 s ou si des erreurs 5xx apparaissent : référent infrastructure avec les mesures `curl` et l'heure de début Zabbix.

---

## Fiche 5 — Bascule de la VIP (Warning)

**1. Signification :** la VIP est maintenant portée par **n2** (`last(/n2/cluster.vip.local)=1 and last(/n1/cluster.vip.local)=0`). Le déclencheur signale le passage du service sur n2. Le retour sur n1 entraîne la résolution du problème, sans créer un nouvel événement PROBLÈME spécifique au retour.
**2. Impact :** aucun si n2 est sain ; dégradé si n2 a une configuration différente (cas ORE-2043 : page en version 1.0).
**3. Vérifications immédiates :**
1. `curl` VIP `/health` → `200`.
2. Version servie : `curl -s http://10.0.10.240/ | grep -o "version [0-9.]*"` et `curl -sI http://10.0.10.240/ | grep -i X-App-Version` → attendu la même version (ex. `version 1.1`, `X-App-Version: 1.1`).
3. Sur n1 : `pcs status`, `pcs quorum status` et `pcs constraint --full` → attendu 2 nœuds Online, quorum, aucune contrainte de test.
4. Sur le porteur : `systemctl is-active nginx`, `ss -lntp | grep ':80 '`, `ip -4 -o addr show | grep 10.0.10.240`.
5. `tail -n 40 /var/log/zabbix/alerts.log` ; `journalctl -u pacemaker --since '-15 min' --no-pager`.
**4. Actions autorisées :** si test ou bascule planifiée, remettre sur n1 : `pcs resource move oreade_web n1`, `sleep 3`, `pcs resource clear oreade_web`, supprimer la contrainte de move restante (`pcs constraint delete <id>`), vérifier `pcs constraint --full` vide. Si panne de n1 : ne pas forcer le retour.
**5. Interdit :** ajouter la VIP à la main ; redémarrer n1/n2 ; laisser une contrainte de test.
**6. Escalade :** si la VIP revient en boucle (plusieurs alertes en 10 min) ou si n1 est OFFLINE sans maintenance : référent infrastructure.

---

## Fiche 6 — Agent n1 (ou n2) injoignable (High)

**1. Signification :** Zabbix ne reçoit plus de données de l'agent depuis 3 minutes (`nodata(/n1/agent.ping,3m)=1`). Même contrôle pour n2.
**2. Impact :** aucun si le service répond ; sinon on est aveugle sur la redondance et sur un éventuel split-brain côté nœud muet.
**3. Vérifications immédiates :**
1. `curl` VIP `/health` → `200`.
2. Cluster sur l'autre nœud : `pcs status` et `pcs quorum status` → 2 nœuds Online attendus.
3. Sur `adm` : `zabbix_get -s 10.0.10.62 -k agent.ping` → attendu `1`.
4. Sur n1 : `systemctl is-active zabbix-agent2`, `journalctl -u zabbix-agent2 -n 30 --no-pager`, `ss -lntp | grep 10050`.
5. Réseau : `nft list ruleset` sur n1 et admin → chercher un blocage `tcp dport 10050` ; `ping -c 2`.
6. Configuration : `grep -E '^(Server|ServerActive|Hostname)=' /etc/zabbix/zabbix_agent2.conf` → `Server=10.0.10.61`, `Hostname=n1` ; conformité `--check --limit n1`.
**4. Actions autorisées :** `systemctl restart zabbix-agent2` si arrêté puis retester ; retirer une règle nft de test ; appliquer `ansible-playbook site.yml --limit n1` si écart.
**5. Interdit :** redémarrer la VM ; modifier à la main un fichier géré par Ansible ; supprimer l'hôte dans Zabbix.
**6. Escalade :** si toujours injoignable en **15 minutes** ou si le nœud ne répond plus : référent infrastructure. Si d'autres alertes cluster arrivent, les traiter en priorité.

---

## Fiche 7 — Écart de version servie ou de configuration (pas encore un déclencheur Zabbix)

**1. Signification :** la page servie par la VIP n'est pas celle attendue (corps et en-tête `X-App-Version` différents, ou écart `--check --diff`). Une modification manuelle est passée hors Ansible.
**2. Impact :** selon le nœud qui porte la VIP, l'utilisateur voit une ancienne version ; les en-têtes annoncent la nouvelle.
**3. Vérifications immédiates :**
1. `curl -s http://10.0.10.240/ | grep -o "version [0-9.]*"` et `curl -sI http://10.0.10.240/ | grep -i X-App-Version` → attendu `version 1.1` et `X-App-Version: 1.1`.
2. `ansible-playbook site.yml --check --diff` → attendu `changed=0` ; si `changed=1` sur n2 avec diff sur `/var/www/oreade/index.html` : dérive confirmée.
3. `pcs status` : identifier le nœud porteur.
**4. Actions autorisées :** corriger **par Ansible** (`ansible-playbook site.yml`), refaire `--check --diff` (attendu `changed=0`), revérifier la version par la VIP.
**5. Interdit :** corriger le fichier à la main ; redémarrer nginx ou la VM ; changer la VIP de nœud pour cacher le problème.
**6. Escalade :** si `--check --diff` échoue ou si deux versions subsistent : référent infrastructure. Piste : contrôle Zabbix « bonne version servie ».

---

## Fiche 8 — Disque n1 (ou n2) presque plein > 80 % (Warning) / plein > 90 % (High)

**1. Signification :** `last(/n1/vfs.fs.dependent.size[/,pused])>80` (Warning) ou `>90` (High). Le **Warning dépend du High du même nœud** : quand le High est en problème (> 90 %), le High est prioritaire et le Warning est masqué. Le High n'a aucune dépendance : il n'est jamais bloqué par le Warning. Même contrôle pour n2.
**2. Impact :** aucun à court terme ; dégradé à coupure si le disque se remplit (écritures, logs).
**3. Vérifications immédiates :**
1. Sur le nœud concerné : `df -h /` et comparer avec *Latest data* (`FS [/]: Space: Used, in %`).
2. `du -xh --max-depth=1 / | sort -h | tail -10` ; `journalctl -p err --since '-1h' --no-pager`.
3. `curl -s -m 3 -o /dev/null -w "%{http_code}\n" http://10.0.10.240/health` → `200`.
4. Si High : `pcs status` et `pcs quorum status` → porteur Started, autre nœud Online.
**4. Actions autorisées :** libérer uniquement journaux/temporaires identifiés (`journalctl --vacuum-size=100M`, fichiers `.tmp`/`.old` non applicatifs) ; si le porteur ne peut plus écrire, basculer vers l'autre nœud (`pcs resource move oreade_web <autre>`, puis `pcs resource clear`, puis supprimer la contrainte de move restante).
**5. Interdit :** supprimer `/var/www/oreade/` ou la configuration nginx ; redémarrer les deux nœuds ; ignorer l'alerte.
**6. Escalade :** si disque > 90 % (High), à 100 %, si l'écriture échoue ou si la bascule ne suffit pas : référent infrastructure immédiatement (moins de 15 minutes), avec `df -h` et résultat du `du`.

---

## Annexe — repères

- Arrêt/démarrage propre d'un nœud : `systemctl stop pacemaker`, `systemctl stop corosync` (arrêt) ; `systemctl start corosync`, attendre 4 s, `systemctl start pacemaker` (démarrage).
- Vérifier un porteur VIP : `ip -4 -o addr show | grep 10.0.10.240` sur n1 **et** n2 ; `pcs status` ; `pcs quorum status`.
- Ne pas confondre `min()` (minimum de la fenêtre), `avg()` (moyenne) et `max()` (maximum de la fenêtre) dans les déclencheurs.
- Les règles nftables de test doivent être supprimées par handle après identification (`nft list ruleset`), jamais par `nft flush ruleset`.
- Historique : l'incident ORE-2042 s'est produit avant le QDevice, avec `two_node: 1` ; les fiches TP5 le décrivent comme configuration historique.
