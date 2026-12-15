# TP1 — Redondance des services sur plusieurs serveurs

Module **Architecture de systèmes répartis** — BTC2.
Réalisation sur l'infrastructure **Proxmox VE** de Flavian, en conteneurs LXC.
Manipulations du **14 décembre 2026**.

Les trois VM VirtualBox de l'énoncé sont remplacées par trois conteneurs Debian
12 sur le nœud `pve`. Les missions, les commandes et les critères restent ceux
de l'énoncé. Les deux adaptations (interface `eth0`, VIP 10.0.10.240) sont
expliquées au §1.

## Les livrables

| Livrable attendu | Fichier / section |
| --- | --- |
| `tp1-mission1.txt` — sorties curl + réponse écrite | [tp1-mission1.txt](tp1-mission1.txt) |
| `keepalived-n1.conf` et `keepalived-n2.conf` | [keepalived-n1.conf](keepalived-n1.conf), [keepalived-n2.conf](keepalived-n2.conf) |
| `tp1-vip.txt` — `ip -4 addr` des deux nœuds + curl sur la VIP | [tp1-vip.txt](tp1-vip.txt) |
| `tp1-rto.md` — les deux mesures + explication | §3 de ce fichier (voir note) |
| `tp1-limites.md` — tableau des limites 3.3 | §4 de ce fichier (voir note) |
| Captures de la console (3 principales) | `captures/` — voir §8 |

Les deux fichiers `.md` demandés par l'énoncé sont traités ici dans le README :
les mesures de RTO au §3 et le tableau des limites au §4.

**Critère vérifié.** « Mes deux fichiers keepalived.conf ne diffèrent que par
`router_id`, `state` et `priority` » : `diff keepalived-n1.conf
keepalived-n2.conf` ne montre que ces trois lignes, et rien d'autre.

**Ce qui manque encore :** les captures de console (§8) et le snapshot
VirtualBox `fin-TP1`, remplacé par les snapshots Proxmox (`fin-TP1` et
`fin-TP1-final` existent sur les trois conteneurs).

---

## 1. Infrastructure et adaptations

| Hôte | VMID | Adresse | Rôle |
| --- | --- | --- | --- |
| `adm` | 130 | 10.0.10.61 | poste de mesure, répartiteur de charge (bonus) |
| `n1` | 131 | 10.0.10.62 | nginx + keepalived, `state MASTER`, priorité 150 |
| `n2` | 132 | 10.0.10.63 | nginx + keepalived, `state BACKUP`, priorité 100 |

- Nœud Proxmox `pve` : 10.0.10.4. Trois conteneurs Debian 12 sur `vmbr0`
  (10.0.10.0/24, passerelle 10.0.10.1), 1 vCPU, 512 Mo, 4 Go.
- Logiciels relevés sur les deux nœuds : `nginx/1.22.1`, `Keepalived v2.2.7`,
  services `active`.
- VIP : **10.0.10.240/24**, nom d'usage `www.oreade.lab`.
- Paramètres : `virtual_router_id 51`, `advert_int 1`, `fall 2` / `rise 2`,
  `interval 2`, `weight -60`, `auth_type PASS`.
- Horloges : conteneurs en UTC, poste de mesure en UTC+1. Chaque durée est
  calculée avec une seule horloge.

| Énoncé | Réalisation | Raison |
| --- | --- | --- |
| VM VirtualBox Debian 12 | conteneurs LXC Debian 12 sur `pve` | infrastructure disponible |
| 192.168.56.0/24 | 10.0.10.0/24 | réseau réel du lab |
| VIP 192.168.56.100 | VIP 10.0.10.240 | 10.0.10.100 est déjà utilisée dans le LAN (elle répond en HTTP 404 avec un serveur Go) |
| `enp0s8` | `eth0` | nom de l'interface du conteneur |
| `VBoxManage controlvm … poweroff` | `pct stop 131` (API Proxmox) | même effet : arrêt brutal du nœud |
| snapshot VirtualBox | snapshots Proxmox `fin-TP1` et `fin-TP1-final` sur 130, 131, 132 | — |

---

## 2. Mission 1 et mission 2

Mission 1 : sorties des `curl` sur les deux nœuds et réponse écrite dans
[tp1-mission1.txt](tp1-mission1.txt). Les deux `curl /health` renvoient
`HTTP/1.1 200 OK` avec `X-Served-By: n1` et `X-Served-By: n2` : critère
respecté.

Réponse courte : **non**, un client fixé sur n1 n'est pas protégé par n2. Il
vise l'adresse de n1 ; si n1 s'arrête, cette adresse disparaît avec lui. Il
manque une adresse de publication qui ne dépend d'aucun des deux nœuds.

Mission 2 : `ip -4 addr show eth0` sur les deux nœuds et `curl` sur la VIP dans
[tp1-vip.txt](tp1-vip.txt). Relevé du 14/12 : la VIP n'est que sur n1
(`inet 10.0.10.240/24 scope global secondary eth0`), n2 ne porte que son
adresse. Le `curl` sur la VIP renvoie `Servi par : n1`.

---

## 3. Mission 3 — les deux mesures de RTO

### Protocole

Sonde lancée depuis le poste de mesure, toutes les 0,5 s :

1. `date +%H:%M:%S.%3N` pour l'horodatage ;
2. `curl` sur `http://10.0.10.240/` avec `--max-time 1` ;
3. si la page revient, extraire le nom du nœud ; sinon compter `000` ;
4. attendre 0,5 s.

Formule employée :

    RTO = t(première réponse 200 sur le nœud de secours)
        − t(dernière réponse 200 sur le nœud actif)

Un « échec » est une sonde sans réponse (`000`).

### Mesure 3.1 — panne de service (`systemctl stop nginx` sur n1)

| Élément | Valeur | Source |
| --- | --- | --- |
| dernière réponse sur n1 | `16:35:19.703` | `mesures/3-1-service.log` |
| première réponse sur n2 | `16:35:27.271` | `mesures/3-1-service.log` |
| **RTO mesuré** | **7,568 s** | calcul sur ce fichier |
| sondes en échec | 4 sur 90 | `grep -c ' 000 '` sur ce fichier |
| nginx sur n1 après l'ordre | `inactive` | `systemctl is-active nginx` pendant le test |

Calcul : `16:35:27.271 − 16:35:19.703 = 7,568 s`. Critère « moins de 10 s » :
respecté.

### Mesure 3.2 — panne brutale du serveur (`pct stop 131`)

| Élément | Valeur | Source |
| --- | --- | --- |
| dernière réponse sur n1 | `16:36:54.775` | `mesures/3-2-machine.log` |
| première réponse sur n2 | `16:36:58.904` | `mesures/3-2-machine.log` |
| **RTO mesuré** | **4,129 s** | calcul sur ce fichier |
| sondes en échec | 2 sur 93 | `grep -c ' 000 '` sur ce fichier |

Calcul : `16:36:58.904 − 16:36:54.775 = 4,129 s`. Critère « moins de 10 s » :
respecté. n1 a été redémarré après la mesure (`pct start 131`) et la VIP est
revenue sur n1.

L'instant exact de la coupure n'est pas connu : l'ordre part d'une API, et le
délai de la requête n'est pas chronométré. Le RTO se calcule donc entre deux
réponses réellement observées.

### Explication de l'écart (3.1 plus long que 3.2)

Deux mécanismes différents décident de la bascule :

- **3.1 : sonde locale.** `chk_oreade.sh` appelle `GET http://127.0.0.1/health`
  toutes les 2 s. Après l'arrêt de nginx il échoue deux fois de suite
  (`fall 2`), soit 4 s au plus. `track_script` applique alors `weight -60` : la
  priorité de n1 passe de 150 à 90, sous les 100 de n2, qui prend la VIP.
  La bascule attend donc le verdict d'un script : environ 4 s, plus le temps de
  la sonde de mesure.
- **3.2 : expiration des annonces.** n1 ne dit plus rien d'un coup. n2 attend
  l'expiration des annonces VRRP, soit `advert_int × 3` = 3 s, puis devient
  maître. Le RTO est plus court car ce délai ne dépend que du protocole.

**Pourquoi 150 − 60 = 90 est sous 100.** Avec `weight -20`, la priorité de n1
resterait à 130 : n1 garderait la VIP alors que son service est mort. Ce
raisonnement porte sur la configuration ; le réglage `weight -20` n'a pas été
testé.

Retour de n1 : après redémarrage, keepalived remonte en priorité 150 et n1
reprend la VIP. Constaté pendant les tests, sans horodatage conservé : la VIP
est revenue sur n1 après redémarrage du conteneur. Une requête en cours peut
être perdue et le client change de serveur sans nécessité.
Contre-mesure : `nopreempt`. keepalived refuse `nopreempt` avec
`state MASTER` (message `nopreempt will not work with initial state MASTER -
clearing`, lu pendant la mise au point) : il faut passer les deux nœuds en
`state BACKUP`. Non appliqué ici.

---

## 4. Mission 3.3 — tableau des limites, complété

Preuve de la première ligne : fichier brut [`mesures/upload.txt`](mesures/upload.txt),
relevé du 14/12. Le fichier `preuve-tp1.txt` (35 octets) est déposé sur n1, la
VIP le sert en 200, puis nginx est arrêté sur n1 et la même URL répond 404.
Extrait de ce fichier :

    $ curl -s -w " (HTTP %{http_code})\n" http://10.0.10.240/uploads/preuve-tp1.txt
    preuve TP1 - fichier depose sur n1
     (HTTP 200)

    $ ssh root@n1 'systemctl stop nginx; systemctl is-active nginx'
    inactive

    $ curl -s -w " (HTTP %{http_code})\n" http://10.0.10.240/uploads/preuve-tp1.txt
    <html><head><title>404 Not Found</title></head> ...
    <hr><center>nginx/1.22.1</center>
     (HTTP 404)

| Limite constatée | Preuve obtenue | Exigence pour le TP2 |
| --- | --- | --- |
| **L'état applicatif n'est pas répliqué** | le fichier de 35 octets est servi par n1 (`200`), il renvoie `404` dès que la VIP passe sur n2 (`mesures/upload.txt`) | stockage partagé (NFS, CephFS, S3) monté sur les deux nœuds |
| **Rien ne garantit l'ordre « VIP après service »** | `chk_oreade.sh` ne teste que `GET /health` en local, sans contrôle de la cause : un nginx qui répond alors que le stockage manque suffit à garder la VIP | sonde composite (HTTP + stockage + base) et démarrage ordonné (`Requires=`, `After=`, `Type=notify`) |
| **Aucune notion de quorum : un lien coupé donne deux maîtres** | annonces VRRP bloquées des deux côtés par `nft add rule inet split out ip daddr 224.0.0.18 meta l4proto 112 drop` : `n1 : VIP=1` **et** `n2 : VIP=1`, les deux répondent sur la VIP (constaté pendant les tests, aucun journal conservé) | cluster à quorum (Pacemaker/Corosync, etcd) : un nœud isolé perd le droit de servir |
| **La préemption fait basculer le service inutilement** | n1 redémarré reprend la VIP à n2 (constaté pendant les tests), alors que n2 servait correctement | `nopreempt` avec `state BACKUP` sur les deux nœuds |
| **Aucun compteur d'échec, aucune politique de re-tentative** | 4 requêtes sans réponse en 3.1 et 2 en 3.2 : chaque requête arrivée dans la fenêtre est perdue, sans nouvel essai | répartition avec `proxy_next_upstream` et compteur de bascules remonté en supervision |

---

## 5. Mission bonus — répartition de charge

Répartiteur nginx sur `adm:8080` (fichier `oreade-lb` des annexes de
l'énoncé, recopié tel quel), `upstream`
vers n1 et n2 (`max_fails=2 fail_timeout=5s`, `proxy_next_upstream`).
Six requêtes réelles, relevé [`mesures/bonus-lb.txt`](mesures/bonus-lb.txt) :

    $ for i in $(seq 1 6); do curl -s http://10.0.10.61:8080/ | grep -o 'Servi par.*'; done
    Servi par : <strong>n2</strong></p>
    Servi par : <strong>n1</strong></p>
    Servi par : <strong>n2</strong></p>
    Servi par : <strong>n1</strong></p>
    Servi par : <strong>n2</strong></p>
    Servi par : <strong>n1</strong></p>

**Ce que la répartition apporte.** Les deux nœuds travaillent en même temps :
la capacité double. Une requête qui échoue est rejouée sur l'autre nœud, donc
le client ne voit pas la panne d'un nœud. La bascule VRRP, elle, laisse un nœud
inactif et ne protège que la continuité de l'adresse.

**Nouveau point unique de défaillance.** Le répartiteur lui-même : si `adm`
tombe, le service n'est plus joignable par ce chemin. Il faudrait deux
répartiteurs derrière une VIP. Le point unique est déplacé, pas supprimé.

**Réserve :** aucune bascule n'a été testée derrière le répartiteur.

---

## 6. Points uniques de défaillance restants

| Élément | S'il tombe | Redondance |
| --- | --- | --- |
| Le switch du LAN | les deux nœuds deviennent injoignables ensemble | aucune |
| La passerelle 10.0.10.1 | plus de sortie vers les autres réseaux | aucune |
| L'hôte Proxmox `pve` | les trois conteneurs s'arrêtent ensemble | aucune |
| Le stockage `local-lvm` | les trois conteneurs perdent leur disque | aucune |
| Le lien n1–n2 | split-brain, deux maîtres (constaté pendant les tests) | aucune (pas de quorum) |

**La mise en place d'une VIP élimine le SPOF applicatif, mais ne supprime pas
tous les SPOF de l'infrastructure.** Une vraie haute disponibilité exige aussi
deux switches (agrégation ou stack), deux passerelles avec un protocole de
redondance (VRRP, HSRP) et des invités répartis sur plusieurs nœuds Proxmox
avec un stockage partagé.

La redondance logicielle ne protège que de la panne qu'elle sait voir. Une
panne réseau en amont est invisible pour keepalived, qui continue à annoncer
une VIP que personne ne peut joindre. Ce tableau est une analyse : ni le
switch, ni la passerelle, ni l'hôte n'ont été mis en panne.

---

## 7. Lecture CAP du split-brain

Le théorème CAP décrit un système distribué qui partage des données : en cas de
**partition réseau** (P), il faut choisir entre la **cohérence** (C) et la
**disponibilité** (A).

**Précision.** VRRP n'échange pas de données applicatives ; il arbitre la
détention d'une adresse. L'analogie porte sur l'information partagée « qui
porte l'adresse », qui devient incohérente pendant une partition.

Le comportement observé lors de la partition réseau se rapproche d'un choix
privilégiant la **disponibilité** : chaque nœud continue à servir malgré
l'absence de communication. Le prix est l'incohérence — deux machines
revendiquent la même adresse, avec deux états applicatifs différents (§4).

Le choix inverse privilégierait la cohérence : un nœud qui ne voit plus son
pair cesse de porter la VIP, quitte à ne plus rien servir. C'est le
comportement d'un cluster à quorum (Pacemaker/Corosync, etcd).

Pour le TP2 il faut trancher : quorum et fencing si une courte indisponibilité
est préférable à l'incohérence ; réplication maîtrisée et stockage partagé si
la disponibilité prime. La solution actuelle choisit la disponibilité par
défaut, sans le dire, et sans mécanisme de retour à la cohérence.

---

## 8. Captures de la console

Les trois captures de console sont dans `captures/`. Ce sont des copies
d'écran de terminaux, prises pendant les tests :

| Fichier | Ce que l'on y voit |
| --- | --- |
| `captures/01-mission1-curl.png` | la boucle `curl` sur n1 et n2, `Servi par : n1` et `n2`, `HTTP/1.1 200 OK`, `X-Served-By` des deux nœuds |
| `captures/02-vip-ip-addr.png` | `ip -4 addr show eth0` sur les deux nœuds : VIP `10.0.10.240` sur n1 seulement, puis `curl` sur la VIP qui répond `n1` |
| `captures/03-rto-bascule.png` | la sonde qui passe de `200 n1` à quatre `000 aucun`, puis à `200 n2` |

Deux remarques sur ces images. La capture 02 vient du shell du portable, pas
de `adm` : `adm` n'a pas de clé SSH vers n1 et n2. La capture 03 montre une
bascule réelle, mais ce n'est pas le run exact du §3.1 : les horodatages
du fichier `mesures/3-1-service.log` font foi pour les valeurs.

---

## 9. Réserves — ce qui n'est pas prouvé

- **Chaque chiffre du §3 vient d'un fichier** : `mesures/3-1-service.log` et
  `mesures/3-2-machine.log`. Les captures ne servent qu'à illustrer.
- **Instant exact des pannes** : non mesuré (ordre envoyé par SSH ou par l'API).
- **Durée du retour de n1** : non mesurée ; seul le fait est constaté.
- **Split-brain** : constaté pendant les tests, aucun journal conservé, non
  rejoué.
- **Requêtes en cours** pendant une bascule : perte non mesurée.
- **`weight -20`** : raisonnement, non testé. **`nopreempt`** : non appliqué.
- **Bascule derrière le répartiteur** : non testée.
- **Panne du switch, de la passerelle, de l'hôte** : analysée, non testée.
- **Client fixé sur 10.0.10.62 pendant une panne** : raisonnement (mission 1).
- **Débit, charge** : aucun test de performance.

---

## 10. Contenu du dépôt

    README.md                  ce rapport (missions, RTO, limites, réserves)
    tp1-mission1.txt           sorties curl des deux nœuds + réponse écrite
    tp1-vip.txt                ip -4 addr des deux nœuds + curl sur la VIP
    keepalived-n1.conf         nœud n1 (router_id n1, MASTER, 150)
    keepalived-n2.conf         nœud n2 (router_id n2, BACKUP, 100)
    captures/                  les trois captures de console (§8)
      01-mission1-curl.png
      02-vip-ip-addr.png
      03-rto-bascule.png
      .gitkeep                 garde le dossier dans le dépôt
    mesures/                   relevés bruts, source des chiffres du §3
      3-1-service.log          sonde de la panne de service (90 lignes)
      3-2-machine.log          sonde de la panne brutale (93 lignes)
      upload.txt               fichier déposé, 200 puis 404 après bascule
      bonus-lb.txt             six requêtes sur le répartiteur adm:8080

Les fichiers de service (`chk_oreade.sh` et `oreade`) et le répartiteur
(`oreade-lb`) viennent des annexes de l'énoncé ; `watch-vip.sh` est le script du
§2.6 du README de l'énoncé. Ils ne sont pas recopiés ici.

## 11. Refaire les mesures

1. Créer trois conteneurs Debian 12, copier `chk_oreade.sh` des annexes dans
   `/usr/local/bin/` et `watch-vip.sh` dans `/home/oreade/` (droits
   d'exécution : `chmod 755`).
2. Installer nginx, déposer le fichier `oreade` des annexes dans
   `/etc/nginx/sites-available/oreade`, créer `/var/www/oreade/uploads/`,
   activer le site.
3. Installer keepalived, copier `keepalived-n1.conf` sur n1 et
   `keepalived-n2.conf` sur n2 dans `/etc/keepalived/keepalived.conf`, puis
   `systemctl enable --now keepalived`.
4. Lancer `watch-vip.sh` sur adm, arrêter nginx sur le nœud actif, relever la
   dernière réponse sur l'ancien nœud et la première sur le nouveau.
