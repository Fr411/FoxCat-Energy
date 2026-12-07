# 11 · Bilan du soir (notification téléphone)

Sources : `custom_components/foxcat_energy/domain/daily_report.py` (module pur), branchement dans `runtime/coordinator.py` (`_on_daily_report_tick`, `async_send_daily_report`), `ConsumptionSeries.profile()` (`domain/accounting/series.py`).

## Déclenchement
- Un tick par minute (`async_track_time_change`, seconde 0). Il agit si l'interrupteur `daily_report_enabled` est actif, si l'heure locale `HH:MM` égale `daily_report_time` (18:30 par défaut) et si le jour n'a pas déjà été traité (mémoire, perdue au redémarrage).
- Le service `foxcat_energy.send_daily_report` appelle la même fonction, sans tenir compte de l'interrupteur.

## Étapes
1. **Cible** : `daily_report_notify` (`notify.xxx` ou `xxx`), validée ; absente ou introuvable → résultat « échec » avec message, rien n'est envoyé.
2. **Faits** : `EnergyAccounting.view()["today"]` (production, consommation, autoconsommation, autonomie, achat / injection, coût net, économies FoxCat) et titres des alertes de santé actives. Donnée absente ou invalide = 0.
3. **Texte à gabarit** : toujours construit (variantes : journée sans soleil, gain net, économies, alertes).
4. **IA** (facultative) : `ai_task.generate_data` sur l'entité `ai_task` déjà configurée, délai 30 s, instructions françaises avec les seuls chiffres agrégés. Réponse nettoyée (markdown retiré, 420 caractères max, rejetée si vide ou < 12 caractères). Avec IA : ligne de chiffres exacts + commentaire ; sans IA ou en cas d'erreur : texte à gabarit complet.
5. **Graphique** (si `daily_report_chart_enabled`) : Pillow, 960 × 520, production / consommation / achat réseau par quart d'heure, écrit dans `config/www/foxcat/bilan_AAAAMMJJ.png` (3 fichiers conservés), servi en `/local/foxcat/…`. Pillow absent, aucune donnée ou erreur d'écriture → pas d'image.
6. **Envoi** : `notify.<service>` avec `title`, `message` et `data` Android (`image`, `tag`, `channel`). Un échec d'envoi est consigné dans le capteur « Bilan du soir • Dernier envoi », sans exception.

## Sécurités et repli
- Désactivé par défaut ; aucune régulation ne lit ce module (LOI 2 : moteur seul, aucun dashboard).
- Chaque étape optionnelle (IA, graphique) retombe sur l'état antérieur sans bloquer la suivante (LOI 1, point 5).
- Confidentialité : l'IA ne reçoit ni nom, ni identifiant, ni adresse.

## Tests
`tests/test_bilan_soir.py` : défauts, faits, textes, nettoyage IA, cible de notification, orchestration (IA en erreur / délai / vide, graphique en échec, envoi en échec), profil de la série, vrai PNG, purge des fichiers, câblage. **Non couverts** : le coordinateur (tick, appel `ai_task`, `notify`), les entités et le formulaire, exécutables seulement avec Home Assistant.
