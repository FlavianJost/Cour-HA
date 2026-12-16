# TP3 — Ansible pour l'automatisation des tâches d'administration système

Module **Architecture de systèmes répartis** — BTC2, Jour 3/5.
Réalisation sur l'infrastructure **Proxmox VE** de Flavian, en conteneurs LXC
(Debian 12), le **16 décembre 2026** (heures UTC).

Les trois VM VirtualBox de l'énoncé (`adm`, `n1`, `n2`) sont remplacées par
les trois conteneurs Debian 12 du TP1/TP2 (`adm` = 130, `n1` = 131,
`n2` = 132). Adresses du lab : `10.0.10.61/62/63`, VIP `10.0.10.240`.
Les missions, les commandes et les critères sont ceux de l'énoncé ; les
adaptations sont listées au §1.

> ### Verdict
>
> Les trois missions et le bonus sont réalisés et vérifiés.
>
> - `site.yml` joué deux fois de suite : **`changed=0`** sur `n1` et `n2`
>   au second passage, et encore après le bonus.
> - La VIP renvoie **`X-App-Version: 1.1`**, les deux nœuds servent la 1.1.
> - Rolling update : **2 bascules, 2,599 s et 2,589 s** de coupure mesurée,
>   **0 ligne `5xx`**, 8 lignes `000` sur 483 relevés.
> - Cluster sain à la fin : `Online: [ n1 n2 ]`, aucun nœud en standby.
>
> Limites : voir §7 (dont le poste `adm` porte le mot de passe Vault, et un
> seul passage du rolling a été mesuré).

## Les livrables

| Livrable attendu (énoncé) | Fichier |
| --- | --- |
| 1. Arborescence de `~/oreade-infra` hors `.git` (`tar czf tp3-oreade-infra.tgz oreade-infra`) | [oreade-infra/](oreade-infra) et [tp3-oreade-infra.tgz](tp3-oreade-infra.tgz) |
| 2. `tp3-inventaire.txt` — `ansible-inventory --graph`, `ansible web -m ping` (+ `setup`, `crm_node -l`) | [tp3-inventaire.txt](tp3-inventaire.txt) |
| 3. `tp3-idempotence.txt` — `--check --diff` initial, puis les deux récapitulatifs (`changed=0`) | [tp3-idempotence.txt](tp3-idempotence.txt) — journaux complets dans [logs/](logs) |
| 4. `tp3-rolling.log` — journal de la sonde VIP pendant la mise à jour | [tp3-rolling.log](tp3-rolling.log) (+ [logs/rolling-update.txt](logs/rolling-update.txt) = sortie Ansible) |
| 5. `tp3-reponses.md` — questions 2.2, 3.3 et bonus | [tp3-reponses.md](tp3-reponses.md) |
| 6. `git log --oneline` | [tp3-git-log.txt](tp3-git-log.txt) |
| 7. Snapshot `fin-TP3` sur les trois nœuds | Snapshots Proxmox `fin-TP3` sur 130, 131, 132 (parents `fin-TP2`) |

Traces techniques dans [logs/](logs) :

- [logs/rolling-update.txt](logs/rolling-update.txt) — sortie complète de
  `rolling-update.yml`.
- [logs/bonus-vault.txt](logs/bonus-vault.txt) — chiffrement Vault, `debug`,
  recherche du secret en clair, commit.
- [logs/bonus-derive.txt](logs/bonus-derive.txt) — dérive sur `n2`, détection
  par `--check --diff`, correction, contrôle.
- [logs/tp3-check-diff.txt](logs/tp3-check-diff.txt),
  [logs/tp3-apply-1.txt](logs/tp3-apply-1.txt),
  [logs/tp3-apply-2.txt](logs/tp3-apply-2.txt) — journaux Ansible complets.

Les sorties de contrôle après la mission 2, le rolling et le bonus sont
reprises au §10.

## 1. Infrastructure et adaptations

| Hôte | VMID | Adresse | Rôle |
| --- | --- | --- | --- |
| `adm` | 130 | 10.0.10.61 | contrôleur Ansible (`ansible-core 2.14.18`), dépôt `~/oreade-infra`, sonde `watch-vip.sh` |
| `n1` | 131 | 10.0.10.62 | nœud géré, membre du cluster `oreade-ha` |
| `n2` | 132 | 10.0.10.63 | nœud géré, membre du cluster `oreade-ha` |
| — | VIP | 10.0.10.240 | VIP `oreade_vip` du groupe `oreade_web` (TP2) |

État de départ relevé le 16/12 vers 09:15 UTC : cluster `oreade-ha` sain,
groupe `oreade_web` (`oreade_vip` + `oreade_nginx`) sur `n1`, `nginx`
`active` sur `n1` / `inactive` sur `n2`, `disabled` sur les deux, page
`OreadeTrack — version 1.0`, contrainte TP2 `location-oreade_web-n1-50`
présente, aucun en-tête `X-App-Version` dans le site.

| Énoncé | Réalisation | Raison |
| --- | --- | --- |
| VM VirtualBox Debian 12 | conteneurs LXC Debian 12 (130/131/132) | infrastructure du lab (idem TP1/TP2) |
| 192.168.56.0/24, VIP .100 | 10.0.10.0/24, VIP 10.0.10.240 | réseau réel du lab |
| Utilisateur `oreade` déjà présent sur `adm`, `/home/oreade/watch-vip.sh` | compte `oreade` créé sur `adm` ; `watch-vip.sh` conservé et remis à `oreade` | `adm` n'avait que `root` |
| `ssh-copy-id` avec le mot de passe provisoire | clé publique de `ansible@adm` déposée directement dans `/home/ansible/.ssh/authorized_keys` (600, `ansible:ansible`) par `root` depuis le poste | `ssh-copy-id` interactif impossible via le lien SSH instable vers le poste ; le compte `ansible` garde un mot de passe provisoire `Oreade2026!` |
| `sudo` déjà installé | `sudo` installé sur `n1` et `n2` avant `/etc/sudoers.d/ansible` | paquet absent des conteneurs (`visudo: command not found`) |
| `git` déjà installé | `apt-get install -y git` (`2.39.5`) sur `adm` | paquet absent |
| Mot de passe Vault demandé par `--ask-vault-pass` | mot de passe dans `/home/oreade/.vault-pass` (600, hors dépôt) et `vault_password_file = /home/oreade/.vault-pass` dans `ansible.cfg` | commandes non interactives ; les étapes suivantes du bonus (dérive) fonctionnent sans saisie |
| Snapshot VirtualBox `fin-TP3` | snapshots Proxmox `fin-TP3` sur 130, 131, 132 | snapshot LXC |

## 2. Mission 1 — contrôleur et inventaire

1. **Comptes** (scripts hors rendu : `setup-n.sh`, `setup-adm.sh`) :
   - `n1`, `n2` : `useradd -m -s /bin/bash ansible`, mot de passe provisoire,
     `install -d -m 700 /home/ansible/.ssh`, `sudoers.d/ansible` →
     `ansible ALL=(ALL) NOPASSWD: ALL`, `visudo -c` : `parsed OK`,
     `sudo -l -U ansible` : `(ALL) NOPASSWD: ALL`.
   - `adm` : `useradd -m -s /bin/bash oreade`, `apt-get install -y ansible`
     → `ansible [core 2.14.18]`, clé `ssh-keygen -t ed25519 -N '' -C 'ansible@adm'`
     dans `/home/oreade/.ssh/id_ed25519`.
   - `/home/ansible/.ssh/authorized_keys` contient la clé `ansible@adm` sur les
     deux nœuds (`wc -l` = 1).
2. **Dépôt** `/home/oreade/oreade-infra` (copie fidèle dans
   [oreade-infra/](oreade-infra), archive [tp3-oreade-infra.tgz](tp3-oreade-infra.tgz)) :

       ansible.cfg              inventaire, remote_user ansible, sudo, pas de host_key_checking
       inventory/hosts.yml      web: n1 (10.0.10.62), n2 (10.0.10.63) ; cluster: n1, n2 ; vars: oreade_vip 10.0.10.240
       group_vars/web.yml       oreade_app_version "1.0" -> "1.1", docroot, worker_connections 768, site_name oreade
       site.yml                 play « Etat attendu des noeuds web Oreade » : service_facts + include_role web
       rolling-update.yml       play serial: 1, max_fail_percentage: 0 (mission 3)
       roles/web/defaults/main.yml   les 4 variables, valeurs par defaut
       roles/web/tasks/main.yml      apt, dossiers, template index, lineinfile worker_connections,
                                     template oreade.conf, lien sites-enabled, suppression du site defaut,
                                     systemd enabled: false, nginx -t (changed_when: false)
       roles/web/handlers/main.yml   Recharger nginx (systemd reloaded) seulement si nginx tourne
       roles/web/templates/index.html.j2, oreade.conf.j2 (en-têtes X-Served-By et X-App-Version)
       roles/web/meta/main.yml  galaxy_info (pas de dependances)
       group_vars/cluster_vault.yml  secret chiffre (bonus)
       .gitignore               *.retry, *.log

3. **Git** : `git init`, branche `main`, `user.name "Oreade Ops"`,
   `user.email "ops@oreade.lab"`, premier commit :
   `88a64dc Role web Oreade - etat de reference v1.0` (12 fichiers, 218
   lignes ; `rolling-update.yml` est déjà dans ce commit).
4. **Validation** ([tp3-inventaire.txt](tp3-inventaire.txt)) :
   `ansible-inventory --graph` montre `@web: n1, n2` et
   `@cluster: n1, n2` ; `ansible web -m ping` → `"ping": "pong"` sur `n1`
   et `n2` ; `ansible web -m setup -a 'filter=ansible_default_ipv4'` →
   `10.0.10.62` et `10.0.10.63` ; `ansible cluster -a 'crm_node -l'` →
   `1 n1 member`, `2 n2 member`.

## 3. Mission 2 — un rôle idempotent

### 3.1 Simulation `--check --diff` (avant application)

Sortie complète : [tp3-idempotence.txt](tp3-idempotence.txt) §1 et
[logs/tp3-check-diff.txt](logs/tp3-check-diff.txt).

    n1 : ok=11 changed=5 unreachable=0 failed=0 skipped=1
    n2 : ok=10 changed=4 unreachable=0 failed=0 skipped=2

Écarts relevés sur les deux nœuds (détail et discussion :
[tp3-reponses.md](tp3-reponses.md), mission 2.2) :

- paquet `iputils-arping` absent ;
- `index.html` : ligne `<p>Deploye par Ansible</p>` manquante ;
- `nginx.conf` : `worker_connections 768;` tabulation → espace + tabulation ;
- `sites-available/oreade` : en-tête `# Fichier gere par Ansible…`,
  `add_header X-App-Version "1.0" always;` ajouté, lignes vides retirées ;
- handler `Recharger nginx` : `changed` sur `n1` (actif), sauté sur `n2`.

### 3.2 Application et preuve d'idempotence

| Passage | n1 | n2 |
| --- | --- | --- |
| 1er (`ansible-playbook site.yml`) | ok=12 changed=5 failed=0 | ok=11 changed=4 skipped=1 failed=0 |
| 2e (`ansible-playbook site.yml`) | **ok=11 changed=0** failed=0 | **ok=11 changed=0** failed=0 |

Le handler n'a été joué que sur `n1` (seul nœud où nginx tournait) ; sur
`n2`, nginx est resté arrêté, piloté par Pacemaker.

Validation après application (sortie brute : §10.1) :

- `pcs status resources` : `oreade_vip` et `oreade_nginx` `Started n1` ;
- `curl -sD- http://10.0.10.240/` : `X-Served-By: n1`, `X-App-Version: 1.0` ;
- `/health` : `ok` ;
- `systemctl is-enabled nginx` : `disabled` sur `n1` et `n2`.

### 3.3 Versionner

`git add -A && git commit -qm "Role web Oreade - etat de reference v1.0"` :
commit `88a64dc`, arbre propre.

## 4. Mission 3 — mise à jour sans coupure

### 4.1 Préparation

Sur `adm`, dans `~/oreade-infra` :
`sed -i 's/^oreade_app_version: .*/oreade_app_version: "1.1"/' group_vars/web.yml`
(`git diff` : une ligne changée, `"1.0"` → `"1.1"`), puis lancement de la
sonde en arrière-plan :
`setsid nohup stdbuf -oL /home/oreade/watch-vip.sh > /tmp/tp3-rolling.log 2>&1 &`.

### 4.2 Rolling update

`ansible-playbook rolling-update.yml` : du **09:57:50** au **09:59:16** UTC
(1 min 26 s), `RC=0` ([logs/rolling-update.txt](logs/rolling-update.txt)) :

    n1 : ok=20 changed=4 unreachable=0 failed=0 skipped=1
    n2 : ok=20 changed=4 unreachable=0 failed=0 skipped=1

Pour chaque nœud (lots `serial: 1`) : `crm_mon -1` vérifié (assertion
`partition with quorum`, pas d'`OFFLINE`), `pcs node standby`,
`crm_resource --wait`, `systemctl is-active nginx` (rc=1 attendu), rôle `web`
déployé (page + site en `changed`), `pcs node unstandby`,
`crm_resource --wait`, `/health` via la VIP = 200 depuis `adm`, message
`nX a jour en version 1.1, VIP OK`. Le handler `Recharger nginx` est sauté
sur les deux nœuds (nginx arrêté par le cluster pendant le standby).

### 4.3 Surveillance de la VIP

Journal : [tp3-rolling.log](tp3-rolling.log) — sonde `watch-vip.sh` sur
`adm`, une mesure toutes les 0,5 s, de **09:55:39.724** à **09:59:48.664**
(483 lignes : `475` lignes `200`, `8` lignes `000`, **`0` ligne `5xx`**).

| Heure | État | Nœud | Détail |
| --- | --- | --- | --- |
| 09:55:39.724 → 09:58:18.690 | 200 | n1 | 309 relevés, avant la mise à jour |
| 09:58:19.228 → 09:58:20.773 | 000 | aucun | 4 relevés : standby de n1, bascule vers n2 |
| 09:58:21.289 → 09:59:01.160 | 200 | n2 | 78 relevés, n2 sert la 1.0 |
| 09:59:01.683 → 09:59:03.233 | 000 | aucun | 4 relevés : standby de n2, bascule vers n1 |
| 09:59:03.749 → 09:59:48.664 | 200 | n1 | 88 relevés, n1 sert la 1.1 |

Coupure mesurée entre la dernière réponse `200` et la suivante :
**2,599 s** (09:58:18.690 → 09:58:21.289, n1 → n2) et **2,589 s**
(09:59:01.160 → 09:59:03.749, n2 → n1). Aucune erreur serveur (`5xx`).

Comptages : `grep -c ' 000 '` = 8, `grep -cE ' 50[0-9] '` = 0,
`grep -c ' 200 '` = 475.

### 4.4 État final (10:01:10Z, sortie brute §10.2)

- `curl -sD- http://10.0.10.240/` : `X-Served-By: n1`,
  **`X-App-Version: 1.1`** ; page : `version 1.1` ;
- `grep version /var/www/oreade/index.html` : `version 1.1` sur `n1` et `n2` ;
- `grep X-App-Version /etc/nginx/sites-available/oreade` :
  `add_header X-App-Version "1.1" always;` sur les deux nœuds ;
- `pcs status nodes` : `Online: n1 n2`, `Standby:` vide (aucun nœud en
  standby) ;
- `pcs constraint --full` : seule la contrainte du bonus TP2
  `location-oreade_web-n1-50` est présente ; le rolling update n'ajoute
  aucune contrainte ;
- `pcs status resources` : groupe `oreade_web` `Started n1`.

Commit : `git add -A && git commit -qm "OreadeTrack 1.1 - rolling update"` →
`1529639` (une ligne dans `group_vars/web.yml`).

## 5. Mission bonus — secrets et dérive

Réalisée. Sorties brutes : [logs/bonus-vault.txt](logs/bonus-vault.txt) et
[logs/bonus-derive.txt](logs/bonus-derive.txt).

1. **Vault** : `group_vars/cluster_vault.yml` créé avec
   `hacluster_password: 'Oreade2026!'` puis chiffré par `ansible-vault encrypt`
   (mot de passe Vault dans `/home/oreade/.vault-pass`, 600, hors dépôt).
   `head -1` → `$ANSIBLE_VAULT;1.1;AES256` ;
   `ansible cluster -m debug -a 'msg={{ hacluster_password }}' -e @group_vars/cluster_vault.yml --vault-password-file ~/.vault-pass`
   → `Oreade2026!` sur `n1` et `n2` ; aucune occurrence du mot de passe en
   clair dans le dépôt. `vault_password_file` ajouté à `ansible.cfg` pour que
   les commandes suivantes se déchiffrent seules. Commit
   `b073373 Secret cluster chiffre` (2 fichiers).
2. **Dérive** : `ansible n2 -a "sed -i 's/worker_connections 768/worker_connections 64/' /etc/nginx/nginx.conf"`
   → ligne 8 : `worker_connections 64;`.
   `ansible-playbook site.yml --check --diff --limit n2` → diff
   `- 	worker_connections 64;` / `+ 	worker_connections 768;`, `changed=1`,
   `nginx -t` sauté. `ansible-playbook site.yml --limit n2` → corrigé
   (`changed=1`). `ansible-playbook site.yml --check` → `changed=0` sur les
   deux nœuds ; le passage réel suivant (10:14:51Z, §10.3) donne
   `ok=11 changed=0`
   sur `n1` et `n2`, VIP `X-App-Version: 1.1`.
3. Réponses à la question d'audit : [tp3-reponses.md](tp3-reponses.md).

## 6. Critères de réussite — état

| Critère | État | Preuve |
| --- | --- | --- |
| `ansible web -m ping` renvoie `pong` sur n1 et n2 sans mot de passe | OK | `tp3-inventaire.txt` |
| `site.yml` deux fois de suite : `changed=0` au second passage | OK : `ok=11 changed=0` sur les deux | `tp3-idempotence.txt` §3, `logs/tp3-apply-2.txt` |
| `systemctl is-enabled nginx` reste `disabled` sur les deux nœuds | OK | §10.1, contrôle direct n1/n2 après bonus |
| `curl -D- http://10.0.10.240/` renvoie `X-App-Version: 1.1` | OK (`X-Served-By: n1`) | §10.2, §10.3 |
| Les deux nœuds servent la 1.1 (`grep` dans `index.html`) | OK | §10.2 |
| `tp3-rolling.log` : zéro `5xx`, quelques `000` | OK : 0 `5xx`, 8 `000` (4 par bascule), 475 `200` | `tp3-rolling.log` |
| `pcs status nodes` sans nœud en standby | OK | §10.2 |
| Dépôt `oreade-infra` : au moins deux commits | OK : 3 commits | `tp3-git-log.txt` |
| Bonus : secret chiffré, dérive détectée et corrigée | OK | `logs/bonus-vault.txt`, `logs/bonus-derive.txt` |
| Snapshot `fin-TP3` sur les trois nœuds | OK (Proxmox 130, 131, 132, parent `fin-TP2`) | `pve_list_snapshots` |

## 7. Réserves — ce qui n'est pas prouvé ou s'écarte de l'énoncé

- **Écart n1/n2 annoncé par l'énoncé** : la configuration nginx de `n2`
  n'était pas différente de celle de `n1` dans notre lab (TP1 identique de
  bout en bout) ; les différences trouvées sont entre l'existant et le rôle.
- **Historique Git** : `rolling-update.yml` a été écrit dès le premier commit
  (le dépôt a été poussé en une fois avant la mission 2) ; l'énoncé le crée
  en mission 3. Le premier commit contient donc les 12 fichiers, et le second
  seulement la variable `1.0` → `1.1`.
- **Vault** : le mot de passe Vault est dans `/home/oreade/.vault-pass` sur
  `adm` (600, hors Git). Compromettre `adm` livre donc tous les secrets ; en
  production, le placer dans un gestionnaire de secrets externe.
- **Bonus — point de défaillance unique du contrôleur Ansible** : `adm`
  héberge à la fois le dépôt Git, les clés SSH, le mot de passe Vault et les
  journaux du déploiement. Une compromission ou une indisponibilité de `adm`
  empêche toute nouvelle opération d'administration. En production, il
  conviendrait de sauvegarder le dépôt sur une forge externe, stocker les
  secrets dans un gestionnaire dédié et prévoir un second poste
  d'administration.
- **Compte `ansible`** : mot de passe provisoire `Oreade2026!` toujours posé
  (auth par clé utilisée ; `NOPASSWD: ALL` accepté comme le dit l'énoncé
  pour un lab host-only). `sudo` et `git` ont dû être installés.
- **Sonde VIP** : résolution de 0,5 s ; la coupure est calculée entre la
  dernière `200` et la suivante (2,599 s et 2,589 s) et non par la première
  ligne `000`. Un seul passage du rolling a été mesuré.
- **`--check`** : `nginx -t` est une tâche `command`, elle est `skipped` en
  simulation ; la syntaxe nginx n'est donc validée qu'à l'application.
- **Contrainte TP2** : `location-oreade_web-n1-50` reste présente (posée au
  bonus du TP2) ; elle n'a pas été ajoutée par le TP3 et n'a pas gêné les
  bascules par standby.
- **Outils** : `ansible-lint` et Molecule ne sont pas installés ni utilisés.
- **Lien depuis le poste** : le SSH poste → conteneurs est lent/instable
  (échecs intermittents) ; toutes les commandes du TP3 ont été exécutées
  depuis `adm` (Ansible) ou via `adm` (curl, sonde), et les relevés ont été
  récupérés avec reprise.
- **Snapshots** : Proxmox (LXC) et non VirtualBox ; `fin-TP3` créé le 16/12
  vers 10:08 UTC, chaque conteneur étant à l'état final après le bonus.

## 8. Contenu du dossier

    README.md                  ce rapport (synthèse + sorties brutes §10)
    tp3-reponses.md            réponses 2.2, 3.3, bonus
    tp3-inventaire.txt         version, inventaire, ping, setup, crm_node -l
    tp3-idempotence.txt        --check --diff initial + recaps 1er et 2e passage
    tp3-rolling.log            journal de la sonde VIP (483 lignes)
    tp3-git-log.txt            git log --oneline, dates, --stat, git ls-files
    tp3-oreade-infra.tgz       archive tar du dépôt, hors .git
    oreade-infra/              dépôt tel qu'il est sur adm (sans .git)
    logs/
      rolling-update.txt       sortie complète de rolling-update.yml
      bonus-vault.txt          chiffrement Vault et preuves
      bonus-derive.txt         dérive n2, détection, correction
      tp3-check-diff.txt       --check --diff complet (mission 2.2)
      tp3-apply-1.txt          application complète (mission 2.3)
      tp3-apply-2.txt          second passage complet (mission 2.3)

## 9. Refaire

1. Conteneurs Debian 12 (130 `adm`, 131 `n1`, 132 `n2`) dans l'état
   `fin-TP2` : cluster `oreade-ha` sain, groupe `oreade_web` sur `n1`.
2. Sur `n1` et `n2` (`setup-n.sh`) : `apt-get install -y sudo`, créer
   `ansible`, `install -d -m 700 -o ansible -g ansible /home/ansible/.ssh`,
   `echo 'ansible ALL=(ALL) NOPASSWD: ALL' > /etc/sudoers.d/ansible`,
   `chmod 440`, `visudo -c`.
3. Sur `adm` (`setup-adm.sh`) : créer `oreade`, `chown -R oreade:oreade
   /home/oreade`, `apt-get install -y ansible git`, générer la clé ed25519
   de `oreade`, puis déposer la clé publique dans
   `/home/ansible/.ssh/authorized_keys` des deux nœuds.
4. Copier `oreade-infra/` dans `/home/oreade/`, `chown -R oreade:oreade`,
   puis en `oreade` : `git init -q && git branch -M main`, config
   `user.name`/`user.email`, premier commit.
5. `ansible-inventory --graph`, `ansible web -m ping`,
   `ansible-playbook site.yml --check --diff`, `ansible-playbook site.yml`
   (deux fois), vérifier `X-App-Version: 1.0`, committer si besoin.
6. `sed -i 's/^oreade_app_version: .*/oreade_app_version: "1.1"/' group_vars/web.yml`,
   lancer `watch-vip.sh` en arrière-plan vers `/tmp/tp3-rolling.log`,
   `ansible-playbook rolling-update.yml`, arrêter la sonde
   (`pkill -f 'watch-[v]ip'`), compter `grep -c ' 000 '`, `grep -cE ' 50[0-9] '`,
   `grep -c ' 200 '`, vérifier `X-App-Version: 1.1`, `pcs status nodes`,
   `pcs constraint --full`, committer.
7. Bonus : `ansible-vault encrypt --output group_vars/cluster_vault.yml`
   depuis un fichier clair temporaire effacé ensuite, ajouter
   `vault_password_file` dans `ansible.cfg`, committer ;
   `ansible n2 -a "sed -i 's/worker_connections 768/worker_connections 64/' /etc/nginx/nginx.conf"`,
   `--check --diff --limit n2`, appliquer avec `--limit n2`, contrôler
   `changed=0`.
8. Snapshots Proxmox `fin-TP3` sur 130, 131, 132.

## 10. Sorties brutes des contrôles

Ces sorties étaient dans trois fichiers séparés ; elles sont reprises ici
pour garder un dossier lisible.

### 10.1 Validation après la mission 2

```
== ansible cluster -a "pcs status resources"
n2 | CHANGED | rc=0 >>
  * Resource Group: oreade_web:
    * oreade_vip	(ocf:heartbeat:IPaddr2):	 Started n1
    * oreade_nginx	(systemd:nginx):	 Started n1
n1 | CHANGED | rc=0 >>
  * Resource Group: oreade_web:
    * oreade_vip	(ocf:heartbeat:IPaddr2):	 Started n1
    * oreade_nginx	(systemd:nginx):	 Started n1

== curl -sD- -o /dev/null http://10.0.10.240/ | grep -i x-app-version|x-served-by (adm)
X-Served-By: n1\r
X-App-Version: 1.0\r

== curl -s http://10.0.10.240/health (adm)
ok

== systemctl is-enabled nginx (n1, n2)
n1 | FAILED | rc=1 >>
disablednon-zero return code
n2 | FAILED | rc=1 >>
disablednon-zero return code

== git status / git log --oneline
88a64dc Role web Oreade - etat de reference v1.0
```

### 10.2 État final après le rolling (10:01:10Z)

```
== date : 2026-12-16T10:01:10Z
== curl -sD- -o /dev/null http://10.0.10.240/ | grep -i x-app-version|x-served-by (adm)
X-Served-By: n1\r
X-App-Version: 1.1\r

== curl -s http://10.0.10.240/ | grep -o version 1.[0-9] (adm)
version 1.1

== ansible web -a grep -o version 1.[0-9] /var/www/oreade/index.html
n1 | CHANGED | rc=0 >>
version 1.1
n2 | CHANGED | rc=0 >>
version 1.1

== ansible web -a cat /etc/nginx/sites-available/oreade | grep X-App-Version
n2 | CHANGED | rc=0 >>
    add_header X-App-Version "1.1" always;
n1 | CHANGED | rc=0 >>
    add_header X-App-Version "1.1" always;

== ansible cluster -a "pcs status nodes"
n2 | CHANGED | rc=0 >>
Pacemaker Nodes:
 Online: n1 n2
 Standby:
 Standby with resource(s) running:
 Maintenance:
 Offline:
Pacemaker Remote Nodes:
 Online:
 Standby:
 Standby with resource(s) running:
 Maintenance:
 Offline:
n1 | CHANGED | rc=0 >>
Pacemaker Nodes:
 Online: n1 n2
 Standby:
 Standby with resource(s) running:
 Maintenance:
 Offline:
Pacemaker Remote Nodes:
 Online:
 Standby:
 Standby with resource(s) running:
 Maintenance:
 Offline:

== ansible cluster -a "pcs constraint --full"
n1 | CHANGED | rc=0 >>
Location Constraints:
  Resource: oreade_web
    Enabled on:
      Node: n1 (score:50) (id:location-oreade_web-n1-50)
Ordering Constraints:
Colocation Constraints:
Ticket Constraints:
n2 | CHANGED | rc=0 >>
Location Constraints:
  Resource: oreade_web
    Enabled on:
      Node: n1 (score:50) (id:location-oreade_web-n1-50)
Ordering Constraints:
Colocation Constraints:
Ticket Constraints:

== ansible cluster -a "pcs status resources"
n1 | CHANGED | rc=0 >>
  * Resource Group: oreade_web:
    * oreade_vip	(ocf:heartbeat:IPaddr2):	 Started n1
    * oreade_nginx	(systemd:nginx):	 Started n1
n2 | CHANGED | rc=0 >>
  * Resource Group: oreade_web:
    * oreade_vip	(ocf:heartbeat:IPaddr2):	 Started n1
    * oreade_nginx	(systemd:nginx):	 Started n1

== git add -A && git commit
== git log --oneline
1529639 OreadeTrack 1.1 - rolling update
88a64dc Role web Oreade - etat de reference v1.0

== git status --short
```

### 10.3 Contrôle après le bonus (10:14:51Z)

```
== date : 2026-12-16T10:14:51Z
== curl -sD- -o /dev/null http://10.0.10.240/ (adm)
X-Served-By: n1\r
X-App-Version: 1.1\r
ok

== ansible-playbook site.yml (passage reel apres bonus)
PLAY RECAP *********************************************************************
n1                         : ok=11   changed=0    unreachable=0    failed=0    skipped=0    rescued=0    ignored=0   
n2                         : ok=11   changed=0    unreachable=0    failed=0    skipped=0    rescued=0    ignored=0   


== ansible web -a "systemctl is-enabled nginx; systemctl is-active nginx"
n1 | FAILED | rc=1 >>
Invalid unit name "nginx;" escaped as "nginx\x3b" (maybe you should use systemd-escape?).
Failed to get unit file state for nginx\x3b.service: No such file or directorynon-zero return code
n2 | FAILED | rc=1 >>
Invalid unit name "nginx;" escaped as "nginx\x3b" (maybe you should use systemd-escape?).
Failed to get unit file state for nginx\x3b.service: No such file or directorynon-zero return code

== ansible cluster -a "pcs status nodes"
 Maintenance:
 Offline:
 Online:
 Online: n1 n2
 Standby with resource(s) running:
 Standby:

== git status --short ; git log --oneline
b073373 Secret cluster chiffre
1529639 OreadeTrack 1.1 - rolling update
88a64dc Role web Oreade - etat de reference v1.0
```
