# TP2 — Mission 3 : les cinq bascules et leur coût (RTO)

Toutes les mesures du **15 décembre 2026**, sur le cluster `oreade-ha`
(Pacemaker 2.1.5, Corosync 3.1.7, pcs 0.11.5) dans les conteneurs LXC
n1 (10.0.10.62) et n2 (10.0.10.63), VIP **10.0.10.240**.

## Protocole

- Sonde lancée sur `adm` : `/home/oreade/watch-vip.sh` (celle du TP1), toutes
  les ~0,5 s : `date +%H:%M:%S.%3N`, code HTTP de `GET /health`, puis nom du
  nœud qui répond sur `/` (extrait de `Servi par : <strong>n</strong>`).
- Un journal par scénario, relevé brut dans `logs/` (avec `logs/` = copie de
  `/tmp/tp2-*.log` sur `adm`).
- **RTO** = heure de la première réponse `200` sur le nœud qui prend le
  service − heure de la dernière réponse `200` sur le nœud qui le perdait.
- Indisponibilité visible = nombre de lignes `000` (ou `50x`) dans le journal,
  comme demandé (`grep -c ' 000\| 50[0-9]'`). Une ligne vaut ~0,5 s.
- Calculs reproductibles : `tp2-rto.txt` (sortie des scripts `rto.sh` /
  `rto-same.sh`), à partir des cinq journaux.
- Horodatages en UTC (conteneurs et `adm`). Les logs sont ceux de `adm`.

## Tableau 3.4 complété

| Scénario | RTO mesuré | Mécanisme de détection | Visible du client ? |
| --- | --- | --- | --- |
| **3.1 standby** (`pcs node standby n1`) | **2,577 s** (09:39:05.078 − 09:39:02.501) | Ordre d'administration : le nœud n1 passe `standby`, le contrôleur (`crmd`) déplace immédiatement le groupe `oreade_web` vers n2 | Oui : 4 relevés `000` (~2,6 s) |
| **3.1 move** (`pcs resource move-with-constraint oreade_web n1`) | **3,091 s** (09:43:57.517 − 09:43:54.426) | Contrainte de localisation `cli-prefer-oreade_web` (score INFINITY) posée par pcs, puis déplacement par Pacemaker ; contrainte retirée par `pcs resource clear oreade_web` | Oui : 5 relevés `000` (~3,1 s) |
| **3.2 1ᵉʳ kill** (`pkill -9 -f 'nginx: master'` sur n1) | **7,217 s** (10:07:00.622 − 10:06:53.405) | Moniteur `systemd:nginx` (intervalle 15 s) : à la sonde suivante, `not running` → redémarrage **sur place** de nginx sur n1 ; `failcount n1 = 1` | Oui : 13 relevés `000` (~7,2 s) |
| **3.2 2ᵉ kill** (même ordre, < 120 s après) | **11,324 s** (10:07:50.385 − 10:07:39.061) | 2ᵉ échec du moniteur dans la fenêtre `failure-timeout=120s` : `migration-threshold=2` atteint (`failcount n1 = 2`) → déplacement du groupe vers n2 | Oui : 21 relevés `000` (~11,3 s) |
| **3.3 poweroff** (arrêt brutal de n2, nœud actif) | **9,595 s** (10:10:31.082 − 10:10:21.487) | Perte du nœud : `Token has not been received in 2250 ms` puis `token timed out (3000ms)` ; nouveau membership (`Sync left: 2`) ; n1 seul avec quorum (`two_node: 1`) reprend le groupe | Oui : 4 relevés `000` (~9,6 s), dont un où `/` répond déjà n1 mais `/health` est encore `000` (VIP posée, nginx pas prêt) |

## Lecture des chiffres

On constate que la bascule administrative est la plus rapide (≈ 3 s :
2,577 s pour `standby`, 3,091 s pour `move`), alors que les bascules
applicatives sont fortement influencées par l'intervalle de monitoring
(15 s) : 7,217 s au 1ᵉʳ kill, 11,324 s au 2ᵉ kill (détection du 2ᵉ échec puis
migration). Le RTO n'est donc pas seulement dépendant de Pacemaker mais
également du paramétrage des opérations de surveillance (`monitor
interval=15s` sur `oreade_nginx`).

## Journaux bruts (dans `logs/`)

| Fichier | Contenu | Lignes | Lignes `000` |
| --- | --- | --- | --- |
| `tp2-3.1-standby.log` | sonde pendant `standby n1` puis `unstandby n1` | 274 | 4 |
| `tp2-3.1-move.log` | sonde pendant `move-with-constraint` puis `clear` | 317 | 5 |
| `tp2-3.2-kill1.log` | sonde du 1ᵉʳ kill jusqu'au redémarrage sur place | 120 | 13 |
| `tp2-3.2-kill2.log` | sonde du 2ᵉ kill jusqu'à la reprise sur n2 | 178 | 21 |
| `tp2-3.3-poweroff.log` | sonde pendant l'arrêt de n2 et la reprise sur n1 | 275 | 4 |

Remarque : le journal `tp2-3.2-kill1.log` a été coupé à la fin de la 1ʳᵉ
panne (avant le 2ᵉ kill, qui a son propre journal). Les compteurs exacts
sont dans `tp2-rto.txt`.

## Détails relevés pendant les tests

- **3.1 standby** : `pcs node standby n1` → `Node n1: standby`, `Online: [ n2 ]`,
  groupe `Started n2` ; après `pcs node unstandby n1`, le groupe **reste sur
  n2** (stickiness).
- **3.1 move** : `move-with-constraint` crée
  `Node: n1 (score:INFINITY) (id:cli-prefer-oreade_web)` ; `pcs resource
  clear oreade_web` l'enlève (`Removing constraint: cli-prefer-oreade_web`) et
  `pcs constraint --full` est vide. Sortie brute dans
  [tp2-move-contrainte.txt](tp2-move-contrainte.txt).
- **3.2** : le motif du `pkill` a été écrit `'nginx: [m]aster'` pour que la
  commande lancée par SSH ne se tue pas elle-même (sa ligne de commande
  contient le motif). Après le 2ᵉ échec : `failcount n1 = 2`, groupe
  `Started n2`, puis `pcs resource cleanup oreade_nginx` → `No failcounts`.
- **`failure-timeout=120s`** : constaté pendant les tests, deux essais où le
  2ᵉ kill est arrivé plus de 120 s après le 1ᵉʳ n'ont **pas** déclenché la
  migration : le compteur était retombé à 1. Les deux kills doivent être
  rapprochés (< 120 s).
- **3.3** : arrêt forcé de n2 par l'API Proxmox (`pve_guest_power stop`,
  VMID 132, équivalent de `VBoxManage controlvm … poweroff`) ; sur n1 :
  `Node n2: OFFLINE`, groupe `Started n1`. Après redémarrage de n2
  (`pve_guest_power start`), `Online: [ n1 n2 ]` et le groupe **reste sur n1**
  (pas de retour automatique, contrairement à la préemption VRRP du TP1).

## Extrait de journal de la mission 3.3 (n1, survivant)

Extrait complet : [tp2-journal-3.3.txt](tp2-journal-3.3.txt)
(`journalctl -u corosync -u pacemaker --since '2026-12-15 10:10:15' --until
'2026-12-15 10:14:05'` filtré sur `lost|fenc|stonith|quorum|token`) :

    Dec 15 10:10:23 n1 corosync[4796]:   [TOTEM ] Token has not been received in 2250 ms
    Dec 15 10:10:24 n1 corosync[4796]:   [TOTEM ] A processor failed, forming new configuration: token timed out (3000ms), waiting 3600ms for consensus.
    Dec 15 10:10:27 n1 corosync[4796]:   [QUORUM] Sync members[1]: 1
    Dec 15 10:10:27 n1 corosync[4796]:   [QUORUM] Sync left[1]: 2
    Dec 15 10:10:27 n1 pacemaker-controld[4812]:  warning: Stonith/shutdown of node n2 was not expected
    Dec 15 10:10:27 n1 pacemaker-attrd[4810]:  notice: Node n2 state is now lost
    Dec 15 10:10:27 n1 pacemaker-based[4807]:  notice: Node n2 state is now lost
    Dec 15 10:10:27 n1 corosync[4796]:   [QUORUM] Members[1]: 1
    Dec 15 10:10:27 n1 pacemaker-fenced[4808]:  notice: Node n2 state is now lost
    Dec 15 10:10:27 n1 pacemaker-fenced[4808]:  notice: Purged 1 peer with id=2 and/or uname=n2 from the membership cache
    Dec 15 10:10:28 n1 pacemaker-controld[4812]:  notice: Node n2 state is now lost
    Dec 15 10:10:28 n1 pacemaker-controld[4812]:  warning: Stonith/shutdown of node n2 was not expected
    Dec 15 10:10:29 n1 pacemaker-schedulerd[4811]:  notice: On loss of quorum: Ignore

Le même extrait contient le retour de n2 après redémarrage :
`Dec 15 10:12:31 n1 pacemaker-fenced[4808]: notice: Node n2 state is now
member`, `[QUORUM] Members[2]: 1 2`.

Lecture : la détection de la panne est le **timeout du token Corosync**
(2250 ms puis 3000 ms), pas une sonde applicative ; Pacemaker constate
ensuite `Node n2 state is now lost`, applique `On loss of quorum: Ignore`
(`no-quorum-policy=ignore`) et déplace le groupe vers n1.

## Réserves

- L'instant exact de l'ordre (`pcs …`, `pstop`, `pkill`) n'est pas
  chronométré dans le journal : le RTO se calcule entre deux réponses
  réellement observées par la sonde (granularité ~0,5 s).
- Le RTO des 3.2 dépend de l'intervalle du moniteur (15 s) : il varie selon
  le moment où la panne tombe entre deux sondes.
- Les 3.2 ont été mesurés sur n1 (actif), le 3.3 sur n2 (actif après
  migration). Un seul essai retenu par scénario.
- `watch-vip.sh` fait deux `curl` par boucle : l'intervalle réel est ~0,51 s,
  pas exactement 0,5 s.
