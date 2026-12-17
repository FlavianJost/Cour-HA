# TP4 — Réponses aux deux questions

## 1. Les deux situations que détecte le déclencheur « split-brain suspecté »

Expression du déclencheur 25309 : `last(/n1/cluster.vip.local)+last(/n2/cluster.vip.local)<>1` (Disaster).
`cluster.vip.local` vaut 1 si le nœud porte la VIP 10.0.10.240, 0 sinon. La somme des deux doit toujours valoir **1** : un seul porteur.

Le déclencheur détecte deux anomalies distinctes : une **double attribution de la VIP**, pouvant caractériser un split-brain, ou une **absence totale de porteur**. La deuxième situation ne constitue pas automatiquement un split-brain. Le nom historique du déclencheur est conservé pour ne pas casser la correspondance avec les journaux.

**Situation A — somme = 2 : les deux nœuds portent la VIP (double portage, pouvant être un split-brain).**
Chaque nœud se croit seul membre du cluster (perte du lien Corosync). Lors de l'incident historique ORE-2042, la configuration utilisait `two_node: 1` : chaque nœud gardait le quorum et le groupe `oreade_web`. Deux interfaces portaient alors 10.0.10.240, deux nginx répondaient. Le client croit que tout va bien tant que son cache ARP pointe vers un seul MAC, puis les réponses peuvent devenir incohérentes ou alterner. **Vu pour de vrai pendant ORE-2042** : n1 et n2 portaient tous les deux `10.0.10.240/24` (relevé à 11:13:03 et 11:13:28 UTC), et Zabbix a levé « split-brain suspecté » à 11:10:30.

**Situation B — somme = 0 : aucun nœud ne porte la VIP.**
Par exemple la ressource est arrêtée, ou aucun nœud ne parvient à porter l'adresse, ou un test désactive `oreade_web`. Résultat : personne ne répond sur la VIP alors que chaque nœud peut sembler sain. Ce n'est pas un split-brain mais une indisponibilité. **Vu pour de vrai pendant le test `pcs resource disable oreade_web`** : les deux clés sont passées à 0, et le déclencheur « split-brain suspecté » s'est levé à 10:50:58, en même temps que « VIP indisponible ».

**Note sur la configuration :** cette analyse décrit la configuration utilisée lors de l'incident ORE-2042, avant l'installation du QDevice. La configuration finale utilise un vote tiers (`corosync-qnetd` sur `adm`, `corosync-qdevice` sur n1/n2) et `no-quorum-policy=stop`. Le paramètre `two_node: 1` n'existe plus dans `corosync.conf`.

Le `<> 1` est volontaire : il couvre les deux anomalies. Il peut donner un faux positif bref pendant une bascule normale (moins de 2 secondes pendant que la VIP se déplace, vu lors du bonus bascule et d'ORE-2043) ; c'est acceptable pour un signal Disaster, et le runbook demande de vérifier `pcs quorum status` puis `ip -4 -o addr show | grep 10.0.10.240` sur les deux nœuds avant d'agir.

## 2. Différence entre « enabled » de l'agent Zabbix et « enabled » de nginx

`enabled` est une propriété **systemd** : le service démarre-t-il automatiquement au boot de la machine ? Ce n'est pas la même chose que `active` (le service tourne-t-il maintenant ?).

- **Agent Zabbix (`zabbix-agent2`) : `enabled: true` et `state: started`.**
  Le rôle `monitoring` le démarre et l'active au boot. C'est normal : l'agent doit remonter dès que la machine démarre, même si le nœud ne porte pas le service. Sur n1 et n2, `systemctl is-active zabbix-agent2` = active et `is-enabled` = enabled. C'est ce que l'agent remonte à Zabbix toutes les 30 s via `cluster.nodes.online` et `cluster.vip.local`.
- **nginx : `enabled: false` (volontairement), piloté par le cluster.**
  Le rôle `web` contient la tâche « Interdire le demarrage de nginx par systemd (le cluster en a la charge) » (`systemd: name=nginx enabled=false`). Sur le nœud porteur, le service est `active` mais `disabled`. C'est Pacemaker, via la ressource `ocf:heartbeat:systemd:nginx` du groupe `oreade_web`, qui démarre nginx sur le nœud qui gagne la VIP et l'arrête sur l'autre. Si systemd démarrait nginx au boot, les deux nœuds écouteraient sur le port 80 sans VIP, et le cluster ne maîtriserait plus le service : une panne de la VIP laisserait un nginx actif sur un nœud que rien ne gère. Vérifié réellement : sur n1 `systemctl is-active nginx` = active et `systemctl is-enabled nginx` = disabled ; sur n2, nginx est arrêté quand il ne porte pas la ressource.
