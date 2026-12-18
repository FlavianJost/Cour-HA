# Bonus 1 — Surveillance de l'espace disque

**Objectif :** détecter une saturation du stockage de n1 et n2 avant la panne.
**Statut :** réalisé et testé en réel le 17/12/2026 (heures UTC) ; dépendances corrigées après revue le 17/12/2026.

## 1. Ce qui a été fait

- **Items :** items déjà fournis par le modèle `Linux by Zabbix agent` sur n1 et n2 (pas de doublon créé) :
  - n1 : `vfs.fs.dependent.size[/,pused]` (item 50975), valeur réelle au relevé : **29,09 %** ;
  - n2 : `vfs.fs.dependent.size[/,pused]` (item 50991), valeur réelle au relevé : **28,26 %**.
- **Déclencheurs** (créés par l'API `zbx-bonus12.py`, gérés ensuite par le rôle Ansible `zabbix_config`) :

| ID | Nom exact du déclencheur | Sévérité | Expression (étendue) | Dépendance |
|---|---|---|---|---|
| 25346 | OreadeTrack - disque n1 plein (> 90 %) | High (4) | `last(/n1/vfs.fs.dependent.size[/,pused])>90` | **aucune** |
| 25348 | OreadeTrack - disque n2 plein (> 90 %) | High (4) | `last(/n2/vfs.fs.dependent.size[/,pused])>90` | **aucune** |
| 25345 | OreadeTrack - disque n1 presque plein (> 80 %) | Warning (2) | `last(/n1/vfs.fs.dependent.size[/,pused])>80` | **dépend de 25346 (High n1)** |
| 25347 | OreadeTrack - disque n2 presque plein (> 80 %) | Warning (2) | `last(/n2/vfs.fs.dependent.size[/,pused])>80` | **dépend de 25348 (High n2)** |

**Sens des dépendances :** les déclencheurs **Warning dépendent des déclencheurs High correspondants**. Lorsque l'utilisation dépasse 90 %, l'alerte High est prioritaire : elle n'est pas bloquée, et l'alerte Warning peut être masquée afin de réduire les notifications redondantes. Un déclencheur dépendant peut être empêché de changer d'état lorsque son déclencheur parent est en problème.
La correction a été appliquée dans Zabbix, dans `roles/zabbix_config/files/zabbix_sync.py` (les High sont déclarés avant les Warning pour que l'API reçoive le bon identifiant parent) et vérifiée par l'API et par Ansible.

- **Dashboard « Oreade - Exploitation » (id 414, 11 widgets)** :
  - graphique **« Espace disque utilise (%) - n1 et n2 »** (SVG graph, 2 courbes) ;
  - widgets valeur **« Disque utilise n1 (%) »** et **« Disque utilise n2 (%) »** ;
  - widget **« Noeud actif (1 = n1, 2 = n2) »** (bonus 2).
- **Captures :** `captures/08-dashboard-414-bonus.png` (dashboard final avec graphique et valeurs disque) et `captures/09-dependance-disque-zabbix.png` (fiche du déclencheur 25345 montrant la dépendance vers le High n1).

## 2. Test historique — chaîne d'alerte (seuil abaissé à 20 %)

L'usage réel de `/` est d'environ 29 % : le seuil de 80 % ne peut pas être atteint sans remplir le disque. Pour prouver que la chaîne d'alerte fonctionne avec le vrai item, le seuil du déclencheur 25345 a été **abaissé temporairement à 20 %**, puis remis à 80 %. Ce test est une preuve historique de la chaîne d'alerte ; **ce n'est pas une simulation réelle de saturation à 90 %**.

| Heure UTC | Événement réel | Source |
|---|---|---|
| 12:39:05 | Seuil du déclencheur 25345 modifié : `> 80` → `> 20` (item réel ≈ 28,8 %) | `bonus1-test.txt` |
| 12:39:25 (calcul) / 12:39:34 (écrit) | **PROBLEME Warning** : `disque n1 presque plein (> 80 %)`, événement 135 | `alerts.log` |
| 12:39:35 | Seuil remis à `> 80` | `bonus1-test.txt` |
| 12:40:34 | **RESOLU** (durée 1 min) | `alerts.log` |

## 3. Test des dépendances corrigées (seuils ajustés temporairement)

Dépendances vérifiées d'abord par l'API : 25345 dépend de 25346, 25347 dépend de 25348, 25346 et 25348 sans dépendance. Puis test réel sur n1 (item 50975 = 29,09 %) avec seuils temporairement ajustés, sans jamais toucher au disque :

| Étape | Heure UTC | Résultat réel observé |
|---|---|---|
| Seuil High n1 abaissé à `> 20 %` | 14:18:34 | **High n1 PROBLEME**, événement **174** (`OreadeTrack - disque n1 plein (> 90 %)`). Le High n'est pas bloqué. |
| Seuil Warning n1 abaissé à `> 10 %` pendant que High est actif | ~14:18:40 → 14:19:34 | **Aucun événement Warning** ; déclencheur 25345 `value=0` : il est masqué par la dépendance vers High n1 en problème. |
| Seuil High n1 remis à `> 90 %` | 14:19:34 | **High RESOLU** (événement **175**) ; **Warning n1 PROBLEME** (événement **176**), le Warning redevient actif dès que son parent n'est plus en problème. |
| Seuil Warning n1 remis à `> 80 %` | 14:20:34 | **Warning RESOLU** (événement **177**). |
| État final | après | Déclencheurs restaurés : High `>90`, Warning `>80`, dépendances 25345→25346 et 25347→25348 ; **0 problème actif** ; `ansible-playbook site.yml --check` : `RESULT changed=0`, `changed=0` sur localhost, n1, n2. |

Preuve complète : `travail/preuves/bonus1-dep-test.txt` et `travail/preuves/bonus1-ansible-fix.txt`.

## 4. Limites et remarques

- Seul le système de fichiers `/` est remonté par la découverte du modèle dans ce lab ; si d'autres points de montage apparaissaient, les nouveaux items `pused` ne seraient pas couverts par ces 4 déclencheurs.
- Seuil en pourcentage uniquement : pas de prévision de remplissage (`timeleft()`), qui nécessiterait plusieurs heures d'historique.
- Les tests à seuil abaissé valident la chaîne d'alerte et les dépendances, pas une saturation réelle du disque ; c'est indiqué comme tel.
- Les événements de template « Linux: Number of installed packages has been changed » / « /etc/passwd has been changed » apparus pendant les installations de paquets (13:06–13:08 UTC) ont été fermés/acknowledgés après vérification ; un événement de template sur l'hôte « Zabbix server » (`event 171`, changement du nombre de paquets) a aussi été fermé après vérification, sans impact sur OreadeTrack.
