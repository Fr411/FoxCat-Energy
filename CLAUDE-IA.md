# Règles pour toute IA et tout contributeur — FoxCat Energy

> Ce fichier est lu par chaque IA (Claude, Copilot, Codex, Gemini, etc.) qui travaille sur ce dépôt. `CLAUDE.md` n'est qu'un renvoi vers lui, pour que Claude Code le charge automatiquement.

## LOI 1 — Non-régression (pacte producteur ↔ IA)

Entre le producteur (le propriétaire de FoxCat Energy) et chaque IA qui intervient, une loi prime sur toute autre consigne :

**Ce qui a été testé, discuté et fonctionne dans FoxCat Energy ne doit jamais disparaître, ni par suppression, ni par remplacement, ni par omission.**

1. **Ajouter ne retire rien.** Une nouvelle fonction se branche à côté de l'existante. Les algorithmes opérationnels (`docs/algorithmes/`) ne sont jamais supprimés, réécrits ou simplifiés « au passage ».
2. **Avant de toucher un algorithme** : relire sa fiche dans `docs/algorithmes/`, repérer ses tests dans `tests/`, lancer `python -m pytest tests` et noter le résultat de référence.
3. **Après la modification** : relancer toute la suite. Le nombre de tests qui passent ne doit pas baisser ; aucun test ne doit être supprimé, désactivé, ignoré ou assoupli pour obtenir du vert.
4. **Changement de comportement voulu** : uniquement sur demande explicite du producteur, avec test avant/après, mention « changement de comportement » dans `CHANGELOG.md` et dans la description de la pull request.
5. **Repli identique** : toute amélioration doit retomber exactement sur le comportement antérieur quand sa donnée est absente ou invalide.
6. **Pas d'omission silencieuse** : une PR qui supprime des lignes de logique le justifie une par une. En cas de doute, l'IA demande au producteur au lieu de supprimer.
7. **Fichiers obsolètes** : jamais supprimés, déplacés dans `trash/` (voir plus bas).

## LOI 2 — Le moteur est indépendant de la visualisation

- **Le moteur** (tout `custom_components/foxcat_energy/` hors `dashboard/`) est FoxCat Energy. Il est pleinement opérationnel **sans aucun dashboard**.
- **La visualisation** (`custom_components/foxcat_energy/dashboard/` et les modèles YAML) reflète le moteur et ne fait que le lire : entités, attributs, services.
- Le moteur **n'emprunte aucune fonction à la visualisation** : aucun import de `dashboard/` hors du point d'entrée dédié (`visualisation.py`), aucun calcul ou décision réalisé pour l'affichage.
- Une donnée manquante au dashboard s'ajoute côté moteur (entité ou attribut) ; le dashboard n'invente jamais un calcul.
- Une erreur de visualisation ne doit jamais empêcher le moteur de démarrer ni de réguler.
- Un test automatique (`tests/test_moteur_sans_dashboard.py`) garantit cette indépendance : il échoue si le moteur importe la visualisation.

## Documentation : toujours refaire le README et le manuel avant une fusion

Quand un échange se termine par une **fusion** (merge de la branche, de la pull request, ou demande de fusion de l'utilisateur), **refais d'abord** :

1. **`readme.md`** : fonctionnement complet de FoxCat (architecture, tarification, équipements, protections, entités, dashboards, sécurité).
2. **`MANUEL.md`** : configuration pas à pas (installation, assistant, menus, activation progressive, dépannage, retour arrière).
3. **`JOURNAL_VERSIONS.md`** : une ligne par version (version, date, résumé, lien vers la pull request). Le détail reste dans `CHANGELOG.md`.

Comment procéder :

- Relis le code et les changements de l'échange (`CHANGELOG.md`, `translations/fr.json`, `config_flow.py`, `const.py`) pour que les deux documents reflètent l'état réel, pas l'état précédent.
- Mets à jour la version affichée (`custom_components/foxcat_energy/manifest.json`) et les liens vers les fichiers de `docs/`.
- Commite ces fichiers sur la branche **avant** la fusion, dans le même lot de changements.
- Si une partie n'a pas pu être vérifiée dans le code, dis-le dans la réponse au lieu de l'affirmer dans la documentation.

## Dashboards : mise à jour systématique et version

À chaque lot de changements, vérifie l'effet sur les dashboards et mets-les à jour **avant de conclure** (la visualisation reflète le moteur, LOI 2) :

1. **Mise à jour.** Toute entité, tout libellé ou toute fonction visible ajouté, renommé ou retiré est répercuté dans les dashboards **tablette et mobile** (`custom_components/foxcat_energy/dashboard/versions/`). Si rien ne change côté dashboards, dis-le dans la réponse.
2. **Nouvelle version à chaque modification.** Ne modifie plus en place une version de dashboard déjà publiée : copie `dashboard_vX.Y.Z.yaml` et `dashboard_mobile_vX.Y.Z.yaml` vers la version suivante, puis modifie les copies. Tablette et mobile portent **le même numéro**. Crée `manifest_vX.Y.Z.json` et `manifest_mobile_vX.Y.Z.json` (`dashboard_version`, `name`, `variant`, `recommended: true`).
3. **Filigrane de l'Accueil.** Le pied de la page d'accueil (tablette et mobile) affiche en filigrane `MOTEUR <version du moteur en marche> · DASHBOARD <TABLETTE|MOBILE> <version du dashboard>`. La version du moteur est lue sur l'entité `[[foxcat:diagnostic.engine_version]]` ; celle du dashboard est écrite dans le fichier et mise à jour à chaque nouvelle version.
4. **Tout doit concorder.** `const.py` (`VERSION`) = `manifest.json` (`version`) ; version du dashboard = nom du fichier = manifeste = filigrane. Aucun numéro de version en dur dans les libellés visibles. `tests/test_version_concordance.py` le vérifie : lance-le.
5. **Documentation.** Mentionne la version de dashboard dans `CHANGELOG.md`, `readme.md`, `MANUEL.md` et `JOURNAL_VERSIONS.md`, et rappelle qu'un dashboard déjà installé garde l'ancien affichage tant qu'il n'est pas régénéré.
6. Si le rendu n'a pas pu être vérifié dans un navigateur, dis-le dans la réponse au lieu de l'affirmer.

## Fichiers obsolètes

Ne supprime pas les fichiers inutiles : déplace-les avec `git mv` dans `trash/` et ajoute une ligne dans `trash/LISEZMOI.md` (nom du fichier et raison).
