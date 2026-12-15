# TP2 — Mission bonus : préférence de nœud et simulation à froid

État de départ : après la mission 3.3, le groupe `oreade_web` est sur **n1**.

## Manipulations (sur n1)

    pcs resource move oreade_web n2
    # le groupe passe sur n2 ; pcs 0.11 supprime seul sa contrainte cli-prefer
    pcs constraint --full               # vide
    pcs constraint location oreade_web prefers n1=50
    pcs constraint --full
    #   Resource: oreade_web
    #     Enabled on:
    #       Node: n1 (score:50) (id:location-oreade_web-n1-50)
    crm_simulate -LS | sed -n '/Transition Summary/,/Executing/p'

Les sorties brutes sont dans [preuves-bonus.txt](preuves-bonus.txt) (partie A).

## Prédiction (avant de tester)

`resource-stickiness=100` est un défaut posé sur **chaque** ressource :
`oreade_vip` et `oreade_nginx` valent 100 chacune pour rester sur n2, soit
**200** au total. La préférence `prefers n1=50` ne donne que **50** à n1.
50 < 200 : le groupe **reste sur n2**. Il ne revient sur n1 que si le poids
dépasse 200, donc **à partir de 201**.

## Vérification par simulation (sans toucher à la production)

- `crm_simulate -LS` (CIB réel, poids 50) : `Transition Summary:` **vide**,
  aucune action → le groupe reste sur n2. Prédiction confirmée.
- Scores lus par le simulateur (poids 50) :
  `oreade_vip allocation score on n1: 50` / `on n2: 200`.
- Simulations sur une **copie** du CIB (`cibadmin -Q > /tmp/cib-bonus-50.xml`,
  puis `sed` du score dans une copie, `crm_simulate -x <copie> -S`) :

| Poids de `prefers n1` | Résultat de la simulation |
| --- | --- |
| 50 (production) | aucune action : reste sur n2 |
| 100 | aucune action : reste sur n2 |
| 200 | aucune action : reste sur n2 (égalité, le nœud courant gagne) |
| **201** | `Move oreade_vip ( n2 -> n1 )`, `Move oreade_nginx ( n2 -> n1 )` |
| 250 | idem : `Move oreade_vip ( n2 -> n1 )`, `Move oreade_nginx ( n2 -> n1 )` |

La production n'a pas été modifiée par ces simulations : `pcs constraint
--full` montre toujours `n1 (score:50)` et le groupe est toujours sur n2.

## Réponses

1. **Avec `prefers n1=50` et `resource-stickiness=100`, le groupe revient-il
   sur n1 après son redémarrage ?** Non. La stickiness (100 par ressource,
   soit 200 pour les deux ressources du groupe) est plus forte que la
   préférence 50 : le groupe reste sur n2.
2. **Quel poids faudrait-il pour qu'il revienne ?** Un poids **supérieur à
   200**, donc **201** au minimum (vérifié en simulation : 200 → reste sur
   n2 ; 201 → déplacement vers n1).

## État final retenu

Le bonus laisse la production dans l'état décrit par l'énoncé :
groupe `oreade_web` sur **n2**, contrainte `location-oreade_web-n1-50`
(`n1 score:50`) présente, `pcs constraint --full` sans contrainte de move
(`cli-prefer-*`). Le snapshot `fin-TP2` reste celui de la fin de la
mission 3.3 (groupe sur n1, sans contrainte de préférence).
