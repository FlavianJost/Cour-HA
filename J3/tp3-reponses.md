# TP3 — Réponses aux questions à consigner

Manipulations du **16 décembre 2026** (heures UTC), sur `adm` (10.0.10.61),
`n1` (10.0.10.62) et `n2` (10.0.10.63). Sorties brutes :
[tp3-idempotence.txt](tp3-idempotence.txt), [README.md](README.md) §10.2,
[logs/bonus-derive.txt](logs/bonus-derive.txt).

## Mission 2.2 — les lignes de différence trouvées

**Constat préalable.** Dans notre lab, `n1` et `n2` avaient déjà la **même**
configuration nginx et la même page avant le TP3 (issus du TP1) : un `diff`
des fichiers réels ne montrait qu'une différence, le nom d'hôte dans
`<strong>…</strong>` de `/var/www/oreade/index.html`. La phrase de l'énoncé
(« la configuration de n2 diffère de celle de n1 sur deux lignes ») ne se
vérifie donc pas ici. Les différences relevées sont entre **l'état réel** et
**l'état décrit par le rôle**.

Le `--check --diff` relève les mêmes écarts sur les deux nœuds, donc sur
`n2` (sortie complète dans [tp3-idempotence.txt](tp3-idempotence.txt)) :

1. **Paquet manquant** : `iputils-arping` absent (`iputils-ping` aurait
   aussi été mis à jour) — `changed` en simulation.
2. **`/var/www/oreade/index.html`** : la ligne `<p>Deploye par Ansible</p>`
   manque (ajout `+<p>Deploye par Ansible</p>`).
3. **`/etc/nginx/nginx.conf`** : la ligne `worker_connections 768;` commence
   par une tabulation ; le rôle la réécrit avec une espace puis une
   tabulation :
   `-	worker_connections 768;` → `+ 	worker_connections 768;`.
4. **`/etc/nginx/sites-available/oreade`** :
   - ajout de l'en-tête `+# Fichier gere par Ansible - toute modification locale sera ecrasee` ;
   - ajout de `+    add_header X-App-Version "1.0" always;` (absent de la
     configuration du TP1, qui n'avait que `X-Served-By`) ;
   - suppression des deux lignes vides dans le bloc `server`.

Le handler `Recharger nginx` est simulé en `changed` sur `n1` (nginx actif)
et sauté sur `n2` (nginx arrêté par le cluster).

## Mission 3.3 — `serial: 1` et `max_fail_percentage: 0`

### Question 1 : qu'apporte `serial: 1` que `max_fail_percentage: 0` n'apporte pas, et inversement ?

| Directive | Ce qu'elle apporte | Ce qu'elle n'apporte pas |
| --- | --- | --- |
| `serial: 1` | Des **lots d'un seul hôte** : tout le play s'exécute sur `n1` avant de commencer sur `n2`. Un seul nœud est hors service à la fois, l'autre porte le service (bascule n1→n2 à 09:58:19, n2→n1 à 09:59:01). | Ne dit rien en cas d'échec : sans autre réglage, `n2` est traité même si `n1` a échoué. |
| `max_fail_percentage: 0` | Tolérance **zéro** : au premier hôte en échec (quorum, standby, déploiement…), le play s'arrête et les lots suivants ne sont pas joués. | Ne découpe pas les lots. Avec `serial` absent, les deux hôtes passent en standby **en parallèle** : service coupé, et l'arrêt arrive trop tard. |

`serial: 1` donne l'ordre (donc la disponibilité) ; `max_fail_percentage: 0`
donne l'arrêt net en cas d'échec (donc `n2` n'est pas touché si `n1`
échoue).

### Question 2 : que se passerait-il sans le `crm_resource --wait` ?

`pcs node standby` (comme `unstandby`) est une commande **asynchrone** : elle
demande à Pacemaker une nouvelle configuration et rend la main tout de suite,
pendant que la transition (arrêt de nginx, libération de la VIP, démarrage
sur l'autre nœud) est encore en cours. Sans `crm_resource --wait` :

- **après `standby`** : `systemctl is-active nginx` peut répondre encore
  `active` (le cluster n'a pas fini d'arrêter nginx sur ce nœud) → la tâche
  « Verifier que nginx ne tourne plus sur ce nœud » échoue et, avec
  `max_fail_percentage: 0`, le play s'arrête à tort ; ou bien on déploie la
  nouvelle version pendant que le nœud sert encore, avec un handler qui
  rechargerait nginx sous le contrôle du cluster (risque de redémarrage hors
  Pacemaker) ;
- **après `unstandby`** : le port est rendu au cluster, mais la VIP bascule
  immédiatement sur le nœud concerné sans attendre la fin de la transition
  (départ de nginx de l'autre nœud, arrivée de la VIP, démarrage de nginx) ;
  le test `uri` sur `/health` partirait trop tôt (il réessaie 10 fois toutes
  les 2 s, mais on consommerait des tentatives pour rien), et rien ne garantit
  que le cluster est retombé dans un état stable avant de passer au nœud
  suivant (`serial: 1` enchaînerait le standby de `n2` sur un cluster encore
  en transition).

`crm_resource --wait` bloque jusqu'à ce que le CIB n'ait plus d'action en
attente : c'est lui qui rend les observations fiables (le journal de la sonde
montre 4 lignes `000` par bascule, ~2,6 s, et aucun `5xx`).

## Mission bonus — `--check --diff` comme outil d'audit de conformité

### Pourquoi c'est le bon outil

- **Lecture seule** : le mode `--check` n'écrit rien sur les hôtes ; on peut
  le rejouer à volonté, y compris en production, sans risque.
- **Comparaison à l'état décrit** : chaque module déclaratif (`apt`, `file`,
  `template`, `lineinfile`, `systemd`…) calcule ce qu'il ferait, et `--diff`
  montre la différence exacte (fichier avant/après, paquets à installer).
  C'est exactement la définition d'un audit de conformité : « l'hôte
  correspond-il au code versionné ? ».
- **Même moteur que l'application** : contrairement à un script d'audit
  séparé, c'est le playbook lui-même qui répond, donc le test et la remise en
  conformité ne peuvent pas diverger.
- **Preuve de dérive** : le 16/12, `worker_connections 64` posé à la main sur
  `n2` a été détecté par `--check --diff --limit n2` (diff `64` → `768`,
  `changed=1`), puis corrigé par le playbook (`changed=1`), et un dernier
  `--check` est revenu à `changed=0` sur les deux nœuds
  ([logs/bonus-derive.txt](logs/bonus-derive.txt)).

### Sa limite : ce qu'il ne détecte pas

- **Ce qui n'est pas décrit dans le rôle** : un fichier, un paquet, un compte
  ou un service ajouté à la main hors du périmètre du playbook (le rôle
  n'efface que ce qu'il décrit ; il ne détecte pas les « extras »).
- **L'état dynamique et l'état interne** : processus en cours, contenu des
  données, logs, fichiers temporaires, état applicatif non modélisé.
- **Les tâches `command` / `shell`** : elles ne sont pas exécutées en
  `--check` (ici `nginx -t` est `skipped`). Le contrôle de syntaxe nginx
  n'est donc pas validé en simulation, pas plus que toute action
  impérative non déclarative.
- **Ce que le module ne sait pas lire** : configuration interne d'un
  composant, état du cluster Pacemaker, secrets ou permissions réelles hors
  des objets gérés ; et un module peut se tromper (ex. un `command` sans
  `changed_when`/`creates` renverrait toujours `changed`, ou l'inverse).
- **La conformité de sécurité** : mots de passe faibles, clés, droits réels,
  exposition réseau ne sont pas audités par le playbook (c'est le rôle de
  `ansible-lint`, Molecule ou d'un outil dédié).
- Enfin, `--diff` n'affiche un contenu que pour les modules qui le
  supportent ; le diff porte sur les fichiers/paquets, pas sur les effets de
  bord (rechargement de service, transitions du cluster).

## Bonus 1 — Analyse critique de l'architecture

**Point de défaillance unique du contrôleur Ansible.** Le contrôleur `adm`
héberge à la fois le dépôt Git, les clés SSH, le mot de passe Vault et les
journaux du déploiement. Une compromission ou une indisponibilité de `adm`
empêche toute nouvelle opération d'administration. En production, il
conviendrait de sauvegarder le dépôt sur une forge externe, stocker les
secrets dans un gestionnaire dédié et prévoir un second poste
d'administration.
