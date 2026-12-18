# Bonus — synthèse des 4 bonus réalisés

Les 4 bonus demandés ont été réalisés et testés sur le lab réel le 17/12/2026 (heures UTC). Chacun a sa fiche détaillée avec les sorties et preuves.

| Bonus | Sujet | Statut | Fiche | Preuves clés |
|---|---|---|---|---|
| 1 | Surveillance de l'espace disque (Warning 80 %, High 90 %, graphique dashboard) | Réalisé | `bonus-1-disque.md` | déclencheurs 25345–25348 ; **Warning dépend du High correspondant, High sans dépendance** ; test historique alerte 12:39:34 → RESOLU 12:40:34 ; test dépendances 14:18:34–14:20:34 (High non bloqué, Warning masqué puis déclenché) ; dashboard 414 |
| 2 | Détection automatique des bascules (nœud actif, événement, historique, dashboard) | Réalisé | `bonus-2-bascule.md` | item `oreade.active.node` 51028 (1 = n1, 2 = n2 ; fiable seulement si un seul porteur de VIP) ; bascule test 12:41:16 → problème 12:41:30 → RESOLU 12:43:00 ; retour n1 = résolution sans nouvel événement PROBLEME ; historique événements 101→143 ; widget « Noeud actif » |
| 3 | Déploiement automatisé de la supervision (rôle Ansible + API, idempotence) | Réalisé | `bonus-3-ansible-api.md` | rôle `roles/zabbix_config` commit `959257e` ; dérive testée détectée en `--check` (`changed=1`) puis corrigée ; après correction des dépendances : `RESULT changed=12` puis `--check` `changed=0` partout ; couverture `--check` limitée au script de synchro Zabbix |
| 4 | Sécurisation contre le split-brain (QDevice, quorum, fencing étudié, partition testée) | Réalisé dans le scénario testé ; fencing non activé | `bonus-4-qdevice.md` | qnetd sur `adm`, qdevice sur n1/n2, 3 votes, quorum 2 ; `no-quorum-policy=stop` ; avant : 2 porteurs ; après : n1 seul actif, n2 sans quorum et ressources arrêtées ; limites documentées |

## Bonus déjà présents dans le projet (avant ces 4)

- **Supervision as code / API Zabbix** : tous les objets Zabbix (hôtes, items, scénario web, déclencheurs, média/action, tableau de bord) ont été créés par des scripts Python d'API ; ce travail est prolongé par le rôle Ansible `zabbix_config` du bonus 3.
- **Contrôle conçu « page lente »** (lot 4.1) : scénario web `oreade_health` et déclencheur 25312, testé en réel (latence 1500 ms → alerte 10:56:04 → RESOLU 10:57:31). Voir `projet-controle.md`.

## Limites

Les quatre bonus ont été réalisés dans le cadre du laboratoire. Certaines limites restent identifiées :
- **Fencing non opérationnel** : `stonith-enabled: false`, aucun watchdog dans les conteneurs LXC. Le quorum et le fencing répondent à des problématiques complémentaires : le QDevice ne remplace pas STONITH (un nœud figé qui garde le quorum ne peut pas être éliminé de force).
- **Dépendance à l'environnement LXC** : `adm` (qnetd) est sur le même hôte Proxmox que le cluster ; la perte simultanée de l'arbitre et du lien Corosync n'a pas été testée.
- **Couverture limitée des scénarios de panne** : seul le scénario de partition réseau UDP 5405 a été validé ; perte simultanée arbitre + nœud, blocage d'un nœud conservant ses ressources, perte de `adm` non testés.
- **Validations visuelles** : le dashboard 414 et la dépendance disque ont été capturés (`captures/08` et `09`) ; aucune capture de `pcs quorum status` n'a été prise (preuves horodatées à la place).
- **Tests disque** : réalisés par abaissement temporaire des seuils, pas par une saturation réelle à 90 %.
- **`oreade.active.node`** : fiable seulement si la VIP est portée par un seul nœud ; en double portage ou absence de VIP, la valeur peut être trompeuse.
- **Déclencheur 25308** : `min(...,3m)<2` signale au moins une mesure basse dans la fenêtre de 3 minutes ; ce n'est pas une durée de dégradation.
- **Contrôle page lente** : `min(...,1m)>1` peut ne pas détecter un ralentissement intermittent si une mesure rapide apparaît dans la fenêtre.
- **Rôle Ansible** : `zabbix_config` ne gère pas le dashboard ni l'action d'alerte ; la couverture `--check` des autres tâches reste à considérer.
