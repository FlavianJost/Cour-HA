# Contrôle conçu (lot 4.1) — La page répond-elle vite, pas seulement juste ?

## 1. Question d'exploitation

Le client demande : « Votre page répond-elle vite, pas seulement juste ? »

Un port 80 ouvert et un code 200 ne suffisent pas : une page qui met 3 secondes à répondre est ressentie comme une panne. Il faut mesurer **le temps de réponse de la VIP** (10.0.10.240), là où le client la voit.

## 2. Item et déclencheur

- **Item (hôte `adm`)** : scénario web Zabbix `oreade_health` (id 1), étape `health` : GET `http://10.0.10.240/health`, code attendu `200`, contenu `ok`, intervalle **30 s**, 1 tentative.
  Métrique temps : `web.test.time[oreade_health,health,resp]` (item 50965, 30 s).
- **Déclencheur 25312** : `min(/adm/web.test.time[oreade_health,health,resp],1m)>1`, sévérité **Average**.
  L'action d'alerte réagit à partir de la sévérité 2 (Warning) : une page lente réveille l'astreinte.

**Explication de `min()` :** la fonction `min()` vérifie que **toutes les mesures prises en compte dans la fenêtre d'une minute dépassent le seuil d'une seconde** (le minimum de la fenêtre est supérieur à 1 s). Ce n'est pas une moyenne : Zabbix calcule la moyenne avec `avg()`. Ce choix limite le déclenchement sur un ralentissement isolé.

**Justification de Average :** le service reste disponible (pas de Disaster), mais il est dégradé pour l'utilisateur. Ce n'est ni anodin (Warning), ni une perte de service (Disaster).

## 3. Preuve réelle

Le 17/12/2026 (UTC), sur le lab réel :

1. **10:55:14** — latence réelle sur n1 (porteur de la VIP) : `tc qdisc add dev eth0 root netem delay 1500ms` filtré sur le port source 80. `curl` via la VIP : **3,04 s**.
2. **10:56:04** — Zabbix lève `OreadeTrack - page lente (temps de reponse > 1 s)`, Average, valeur mesurée **3 s**. Extrait de `alerts.log` :

```
2026-12-17 10:56:04 UTC | oreade-astreinte@oreade.lab | [PROBLEME] Average: OreadeTrack - page lente (temps de reponse > 1 s)
Declencheur : OreadeTrack - page lente (temps de reponse > 1 s)
Gravite : Average
Hote : adm - serveur Zabbix
Valeur : Response time for step "health" of scenario "oreade_health". = 3s
```

3. **10:57:29** — suppression de la latence (`tc qdisc del dev eth0 root`). `curl` revient à **0,040 s**.
4. **10:57:31** — Zabbix résout l'alerte : `[RESOLU] ... Duree : 1m 27s`.

Capture : `captures/06-probleme-page-lente.png`. Alerte visible aussi dans `tp4-alerts.log`.

## 4. Faux positifs et limites

- **Pic isolé :** une requête lente unique ne déclenche pas, car `min(...,1m)>1` exige que **toutes** les mesures de la fenêtre d'une minute soient supérieures à 1 s.
- **Limite :** le contrôle peut ne pas détecter immédiatement les ralentissements intermittents : une mesure rapide dans la fenêtre d'une minute (min ≤ 1 s) empêche le déclenchement de l'alerte.
- **Marge :** le temps au repos est d'environ **0,23 ms** ; le seuil de 1 s est plus de 1000 fois la normale. Contrepartie : une dégradation à 0,5 s n'est pas vue (piste : second seuil Warning à 0,5 s).
- **Latence entre `adm` et la VIP :** une saturation réseau de `adm` pourrait aussi déclencher l'alerte ; le runbook dit de recouper avec `curl` depuis `adm` puis depuis le nœud porteur.
- **Non couvert :** la lenteur d'une autre requête que `/health` et la bonne version servie (piste : contrôle de version, voir `tp5-ORE-2043.md`).
