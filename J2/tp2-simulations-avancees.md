# TP2 — Bonus ultime : simulations avancées sur le CIB de production

Preuves brutes : [tp2-simulations-avancees.txt](tp2-simulations-avancees.txt)
(sorties complètes de `crm_simulate`, 15 décembre 2026).

## Méthode

1. Export du CIB de production (sans le modifier) :

       cibadmin -Q > /tmp/cib-production.xml      # 96 lignes

   État exporté : groupe `oreade_web` sur **n1**, `Online: [ n1 n2 ]`,
   contrainte `location-oreade_web-n1-50` (`prefers n1=50`).
2. Chaque scénario est simulé avec `crm_simulate -x <fichier> -S`, qui lit le
   CIB depuis le fichier (pas le CIB vivant), calcule la transition et
   l'affiche (`Transition Summary`, `Executing Cluster Transition`). Aucun
   ordre n'est envoyé au cluster (`pcs property config` et `pcs status`
   vérifiés inchangés en fin de série).
3. Deux façons d'injecter un événement :
   - `-d <nœud>` / `-f <nœud>` : nœud qui tombe (`-d` down, `-f` fail) ;
   - `--op-inject <ressource>_<tâche>_<intervalle>@<nœud>=<code>` : résultat
     d'une opération (ici un `monitor` qui retourne `7` = « not running »).

## Résultats

| Scénario | Commande | `Transition Summary` |
| --- | --- | --- |
| **Perte de n1** (nœud actif) | `crm_simulate -x /tmp/cib-production.xml -d n1 -S` | `Start oreade_vip ( n2 )`, `Start oreade_nginx ( n2 )` ; après : `Online: [ n2 ]`, `OFFLINE: [ n1 ]`, les deux resources `Started n2` |
| **Perte de n2** (nœud inactif) | `crm_simulate -x /tmp/cib-production.xml -d n2 -S` | **vide** — rien à déplacer, le groupe est déjà sur n1 |
| **Perte de nginx — 1ᵉʳ échec** (moniteur 15 s) | `--op-inject oreade_nginx_monitor_15000@n1=7` | `Recover oreade_nginx ( n1 )` — redémarrage sur place, fail-count incrémenté (`fail-count-oreade_nginx#monitor_15000++`) |
| **Perte de nginx — 2ᵉ échec** (CIB intermédiaire) | `--op-inject oreade_nginx_monitor_15000@n1=7` sur `/tmp/cib-nginx-fail1.xml` | `Move oreade_vip ( n1 -> n2 )`, `Recover oreade_nginx ( n1 -> n2 )` — `migration-threshold=2` atteint, le groupe part sur n2 |
| **Perte de la VIP** (moniteur 10 s) | `--op-inject oreade_vip_monitor_10000@n1=7` | `Recover oreade_vip ( n1 )`, puis `Restart oreade_nginx ( n1 ) due to required oreade_vip start` |

## Ce que ces transitions montrent

- **Pacemaker raisonne en événements et en scores.** Une opération de
  surveillance en échec incrémente un compteur (`fail-count`). Avec un seul
  échec, la ressource est **récupérée sur place** (`Recover`). Au deuxième
  échec dans la fenêtre `failure-timeout=120s`, `migration-threshold=2`
  produit un **déplacement** du groupe (`Move`, `Recover n1 -> n2`).
- **Le groupe porte l'ordre et la colocalisation.** Quand la VIP tombe,
  `oreade_nginx` est redémarré « due to required oreade_vip start » : la VIP
  repart d'abord, nginx suit, sur le même nœud.
- **La perte d'un nœud se traduit par un `Start` sur le survivant** (scénario
  perte de n1) ; perdre le nœud inactif ne change rien.
- **Avec `stonith-enabled=false`**, la reprise se fait sans étape de fencing.
  La comparaison avec un CIB où le stonith est actif et outillé est dans
  [tp2-fencing.md](tp2-fencing.md) (et dans la section 5 du fichier brut).

## Limites

- `crm_simulate` calcule des transitions **sans durée** : aucun RTO ne sort
  de ces simulations (les RTO réels sont dans [tp2-bascules.md](tp2-bascules.md)).
- Les événements sont injectés ; le compteur `fail-count` est modifié dans la
  copie en mémoire du CIB, pas en production.
- Une copie du CIB avec `stonith-enabled=true` et `fence_dummy` a été bricolée
  par script (`mkcib.py`, hors rendu) pour la démonstration de fencing ; ce
  n'est pas une configuration de production.
- La production n'a pas changé : groupe `oreade_web` sur n1, `stonith-enabled:
  false`, `no-quorum-policy: ignore`.
