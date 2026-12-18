# Bonus 3 — Déploiement automatisé de la supervision (Ansible + API Zabbix)

**Objectif :** automatiser la configuration de Zabbix avec un rôle Ansible supplémentaire, de façon idempotente.
**Statut :** réalisé, exécuté et vérifié sur le lab le 17/12/2026 ; créé avec le commit `959257e` sur `adm`, corrigé après revue (dépendances disque) et commité lors de la collecte finale.

## 1. Le rôle `roles/zabbix_config/`

```
roles/zabbix_config/
  defaults/main.yml        # URL de l'API (http://10.0.10.61:8080/api_jsonrpc.php), utilisateur Admin
  meta/main.yml            # metadonnees du role
  tasks/main.yml           # verifie python3, deploie le script, l'execute en --check ou --apply
  files/zabbix_sync.py     # moteur de synchronisation idempotent (API JSON-RPC Zabbix 7.0)
```

Le rôle est ajouté comme **3e play** de `site.yml` :

```yaml
- name: Configuration Zabbix par API (supervision as code)
  hosts: localhost
  connection: local
  gather_facts: false
  become: false
  vars_files:
    - group_vars/cluster_vault.yml
  roles:
    - zabbix_config
```

Le mot de passe Admin n'est pas en clair : il est stocké dans le vault Ansible (`group_vars/cluster_vault.yml`, variable `vault_zabbix_admin_password`, fichier chiffré AES256 et commité chiffré). La tâche qui appelle l'API est en `no_log: true`, et seule la sortie utile (`MODE`, `CHANGE ...`, `RESULT changed=N`) est affichée.

## 2. Ce que le rôle déclare et synchronise

- **Groupe d'hôtes** `OreadeTrack`.
- **Hôtes** `adm` (10.0.10.61), `n1` (10.0.10.62), `n2` (10.0.10.63) : groupe, modèle `Linux by Zabbix agent`, interface agent 10050.
- **Items de supervision** :
  - `adm` : `net.tcp.service[http,10.0.10.240,80]` (VIP joignable), `oreade.active.node` (nœud actif, calculé, description incluant sa limite en cas de double portage/absence de VIP) ;
  - `n1` / `n2` : `cluster.nodes.online`, `cluster.vip.local` ;
  - les items disque `vfs.fs.dependent.size[/,pused]` sont fournis par le modèle et utilisés par les déclencheurs disque.
- **Scénario web** `oreade_health` : GET `http://10.0.10.240/health`, 200 + contenu `ok`, 30 s, 1 tentative.
- **11 déclencheurs** (avec leurs dépendances) : VIP indisponible, cluster dégradé, anomalie de portage de la VIP (nom historique « split-brain suspecté »), agent n1/n2 injoignable, page lente, bascule de la VIP, disque n1/n2 High 90 % et Warning 80 %.
- **Dépendances disque (sens corrigé) :**

| Déclencheur | Dépendance |
|---|---|
| 25345 Warning n1 (> 80 %) | 25346 High n1 (> 90 %) |
| 25346 High n1 (> 90 %) | aucune |
| 25347 Warning n2 (> 80 %) | 25348 High n2 (> 90 %) |
| 25348 High n2 (> 90 %) | aucune |

Dans `zabbix_sync.py`, les déclencheurs High sont déclarés **avant** les Warning pour que l'identifiant du parent soit résolu avant la création/mise à jour de l'enfant ; le sens des identifiants transmis à l'API a été vérifié (Warning → dépend de High, High sans dépendance).

## 3. Comment l'idempotence est garantie

`zabbix_sync.py` ne fait pas d'écriture aveugle. Pour chaque objet, il :
1. lit l'état courant par l'API (`hostgroup.get`, `host.get`, `item.get`, `httptest.get`, `trigger.get` avec `expandExpression: true`) ;
2. compare avec l'état désiré (nom, type, délai, description, expression, priorité, commentaire, dépendances, etc.) ;
3. ne crée ou ne met à jour que les objets absents ou différents, et note chaque écart (`CHANGE ...`) ;
4. termine par `RESULT changed=N`.

Le rôle compare `RESULT changed=0` dans la sortie pour positionner `changed_when`. Le script accepte `--check` : il calcule les écarts **sans rien écrire**. **Nuance :** le rôle `zabbix_config` implémente explicitement ce mode de vérification sans écriture pour la synchronisation Zabbix ; la couverture du mode `--check` reste à considérer pour l'ensemble des autres tâches du playbook (rôle `web`, rôle `monitoring`).

## 4. Exécutions réelles (preuves)

- **17/12/2026 — déploiement initial** : `site.yml` complet → `localhost ok=4 changed=0`, `n1 ok=18 changed=0`, `n2 ok=18 changed=0` ; sortie `MODE apply` / `RESULT changed=0`. Les objets (hôtes, items, scénario, 11 déclencheurs) étaient déjà présents et conformes : le rôle n'a rien modifié.
- **Test de non-vacuité (dérive volontaire, preuve historique)** : priorité du déclencheur disque n1 Warning (25345) changée de 2 à 3 par API, puis `ansible-playbook site.yml --check --diff` :

```
TASK [zabbix_config : Synchroniser la supervision OreadeTrack dans Zabbix (API)] ***
changed: [localhost]
"msg": [
    "MODE check",
    "CHANGE declencheur 'OreadeTrack - disque n1 presque plein (> 80 %)' a mettre a jour (priorite)",
    "RESULT changed=1"
]
PLAY RECAP
localhost : ok=4 changed=1 ...   n1 : ok=17 changed=0 ...   n2 : ok=17 changed=0 ...
```

- **Correction par Ansible** : `ansible-playbook site.yml` → `MODE apply`, `CHANGE declencheur ... (priorite)`, `RESULT changed=1`, `localhost ok=4 changed=1`, `n1/n2 changed=0` ; la priorité du déclencheur 25345 est revenue à 2 (vérifié par API).
- **Deuxième passage `--check` après correction** : `MODE check` / `RESULT changed=0`, `localhost changed=0`, `n1 changed=0`, `n2 changed=0` → idempotence prouvée.

### Correction des dépendances disque — nouveau passage réel

Après correction du script (dépendances Warning → High, commentaires du déclencheur « cluster degrade » et « page lente » corrigés, limite ajoutée à la description de `oreade.active.node`) :

```
"MODE apply",
"CHANGE item adm:oreade.active.node a mettre a jour (description)",
"CHANGE declencheur 'OreadeTrack - cluster degrade' a mettre a jour (commentaire)",
"CHANGE declencheur 'OreadeTrack - page lente (temps de reponse > 1 s)' a mettre a jour (commentaire)",
"CHANGE declencheur 'OreadeTrack - disque n1 plein (> 90 %)' a mettre a jour (commentaire,dependance)",
"CHANGE declencheur 'OreadeTrack - disque n2 plein (> 90 %)' a mettre a jour (commentaire,dependance)",
"CHANGE declencheur 'OreadeTrack - disque n1 presque plein (> 80 %)' a mettre a jour (commentaire,dependance)",
"CHANGE declencheur 'OreadeTrack - disque n2 presque plein (> 80 %)' a mettre a jour (commentaire,dependance)",
"RESULT changed=12"
PLAY RECAP
localhost : ok=4 changed=1 ...   n1 : ok=18 changed=0 ...   n2 : ok=18 changed=0 ...
```

Vérification API après application :
```
25346 disque n1 plein (> 90 %)          deps=[]
25345 disque n1 presque plein (> 80 %)   deps=[('25346', '... disque n1 plein (> 90 %)')]
25348 disque n2 plein (> 90 %)          deps=[]
25347 disque n2 presque plein (> 80 %)   deps=[('25348', '... disque n2 plein (> 90 %)')]
```

Deuxième passage `--check` après correction :
```
"MODE check",
"RESULT changed=0"
PLAY RECAP
localhost : ok=4 changed=0 ...   n1 : ok=17 changed=0 ...   n2 : ok=17 changed=0 ...
```

Preuves : `travail/preuves/bonus1-ansible-fix.txt` et `travail/preuves/bonus1-dep-test.txt`. Les anciennes sorties de commandes sont conservées telles quelles comme preuves historiques.

## 5. Limites

- Le rôle couvre les hôtes, les items, le scénario web et les déclencheurs. Le **tableau de bord**, le **type de média / l'action d'alerte** et les utilisateurs ne sont pas gérés par ce rôle : ils restent configurés par les scripts d'API du bonus « supervision as code ». Pour un déploiement complet à partir de zéro, il faudrait ajouter ces objets au rôle.
- La comparaison porte sur nom, type, délai, description d'item, expression, priorité, commentaire et dépendances ; les tags, périodes de grâce et macros ne sont pas comparés.
- Le rôle suppose que le serveur Zabbix et le modèle `Linux by Zabbix agent` existent déjà et que `python3` est présent sur le contrôleur.
- Le mode `--check` sans écriture est garanti par le script `zabbix_sync.py` lui-même ; la couverture du mode `--check` pour les autres tâches du playbook reste à considérer.
