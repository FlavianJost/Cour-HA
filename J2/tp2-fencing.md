# TP2 — Bonus 2 : le fencing (STONITH), documenté et simulé

Preuves brutes des simulations : section 5 de
[tp2-simulations-avancees.txt](tp2-simulations-avancees.txt).

## Le concept

**STONITH** = *Shoot The Other Node In The Head*. Le fencing consiste à
**forcer l'extinction** (ou le redémarrage) d'un nœud devenu douteux, avant de
redémarrer ses ressources sur l'autre nœud.

| | Sans fencing (`stonith-enabled=false`) | Avec fencing (`stonith-enabled=true`) |
| --- | --- | --- |
| Ce que Pacemaker sait | « n1 ne répond plus » | « n1 ne répond plus » |
| Ce que Pacemaker ne sait pas | n1 est-il mort, ou juste coupé du réseau ? Tourne-t-il encore ? | — |
| Action avant reprise | on redémarre le service sur n2 **sans être sûr** que n1 est arrêté | ordre de fencing à l'alimentation (IPMI, PDU, fence_pve) : **extinction forcée** de n1, preuve de mort, puis reprise sur n2 |
| Risque | deux nœuds servent en même temps (split-brain, cas du bonus 1) | un seul nœud peut servir à la fois |

Sans fencing, je ne sais pas si le nœud est mort, je le suppose. Avec
fencing, je force son extinction et je le sais.

## Schémas

Quorum avec témoin (`qdevice`) — la contre-mesure au split-brain :

    n1
     \
      qdevice        (témoin externe : 1 vote)
     /
    n2

Chaque nœud a 1 vote ; avec le `qdevice`, la majorité est de 2 votes sur 3.
Un nœud isolé (1 vote) n'a plus le quorum.

Chaîne de fencing :

    Pacemaker
        ↓
    STONITH
        ↓
    IPMI
        ↓
    Power OFF

## Chaîne de production

    Production (Pacemaker sur n2)
       │ constate la perte de n1 (token Corosync perdu)
       ▼
    STONITH : dispositif de fencing (IPMI/iDRAC/iLO, PDU pilotable,
             fence_pve via l'API Proxmox…)
       │ ordre « reboot » ou « power off »
       ▼
    Alimentation / carte IPMI du serveur n1
       │ extinction forcée (aucun service ne peut plus écrire ni répondre)
       ▼
    Pacemaker démarre oreade_vip puis oreade_nginx sur n2

Variante : **watchdog Linux** (SBD + watchdog matériel ou `softdog`). Chaque
nœud nourrit le chien de garde ; s'il ne le fait plus (blocage, perte du
cluster), le chien de garde redémarre la machine tout seul. Dans notre CIB :
`have-watchdog: false` (aucun watchdog actif).

## État dans le lab

- `stonith-enabled=false` (choix pédagogique du sujet, sans IPMI ni PDU).
- Aucun dispositif de fencing configuré.
- Paquet `fence-agents 4.12.1` installé sur n1 et n2 : `fence_dummy`,
  `fence_pve`, `fence_mpath` existent ; `fence_dummy` sert aux tests.
- Dans Proxmox, l'équivalent manuel d'une extinction forcée est
  `pve_guest_power stop` (utilisé en mission 3.3 pour « poweroff » n2).

## Simulation (sans toucher à la production)

Trois copies du CIB exporté (`cibadmin -Q > /tmp/cib-production.xml`) et
`crm_simulate -x <copie> -f n1 -S` (perte brutale de n1, nœud actif) :

| Cas | CIB simulé | `Transition Summary` |
| --- | --- | --- |
| **A. Sans fencing (production)** | `stonith-enabled=false` | `Start oreade_vip ( n2 )`, `Start oreade_nginx ( n2 )` — reprise immédiate, sans s'assurer que n1 est éteint |
| **B. Stonith activé, aucun dispositif** | `stonith-enabled=true`, aucun agent | **vide** — `Node n1: UNCLEAN (offline)`, ressources toujours `Started n1 (UNCLEAN)` : le cluster refuse de reprendre tant que le nœud n'est pas fence |
| **C. Stonith activé + `fence_dummy`** | `stonith-enabled=true`, `stonith_n1` et `stonith_n2` (`stonith:fence_dummy`, `pcmk_host_list`) | `Fence (reboot) n1 'peer is no longer part of the cluster'`, puis `Move oreade_vip ( n1 -> n2 )`, `Move oreade_nginx ( n1 -> n2 )`, `Start stonith_n1/n2 ( n2 )` |

La production n'a pas changé : après les simulations, `pcs property config`
donne toujours `stonith-enabled: false` et `no-quorum-policy: ignore`, le
groupe est toujours sur n1.

## Ce qu'il faudrait pour un fencing réel en production

1. Un chemin d'alimentation pilotable par nœud : IPMI/iDRAC/iLO, PDU
   pilotable, ou l'API Proxmox (`fence_pve`).
2. Déclarer un dispositif STONITH par nœud (`pcs stonith create …`),
   `stonith-enabled=true`, et tester son fonctionnement (`pcs stonith
   fence`).
3. Un témoin de quorum (`qdevice`) pour ne plus dépendre de `two_node: 1`.
4. Un watchdog (SBD) pour que le nœud se redémarre seul s'il perd le cluster.

## Réserves

- Le fencing n'est **pas actif** sur le cluster : seul `crm_simulate` a été
  utilisé sur des copies du CIB, aucun agent `fence_dummy` n'a été créé en
  production.
- `fence_dummy` un agent de test : il ne coupe aucune alimentation réelle.
- Aucun test de `pcs stonith fence` réel n'a été fait (pas d'IPMI/PDU dans le
  lab).
