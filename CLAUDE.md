# Règles pour Claude Code — FoxCat Energy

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

À chaque lot de changements, vérifie l'effet sur les dashboards et mets-les à jour **avant de conclure** :

1. **Mise à jour.** Toute entité, tout libellé ou toute fonction visible qui est ajouté, renommé ou retiré est répercuté dans les dashboards **tablette et mobile** (`custom_components/foxcat_energy/dashboard/versions/`). Si rien ne change côté dashboards, dis-le dans la réponse.
2. **Nouvelle version à chaque modification.** Ne modifie jamais en place une version de dashboard déjà publiée : copie `dashboard_vX.Y.Z.yaml` et `dashboard_mobile_vX.Y.Z.yaml` vers la version suivante, puis modifie les copies. Tablette et mobile portent **le même numéro**. Crée `manifest_vX.Y.Z.json` et `manifest_mobile_vX.Y.Z.json` (`dashboard_version`, `name`, `variant`, `recommended: true`).
3. **Filigrane de l'Accueil.** Le pied de la page d'accueil (tablette et mobile) affiche en filigrane `MOTEUR <version du moteur en marche> · DASHBOARD <TABLETTE|MOBILE> <version du dashboard>`. La version du moteur est lue sur l'entité `[[foxcat:diagnostic.engine_version]]` ; la version du dashboard est écrite dans le fichier et doit être mise à jour à chaque nouvelle version.
4. **Tout doit concorder.** `custom_components/foxcat_energy/const.py` (`VERSION`) = `manifest.json` (`version`) ; la version du dashboard = nom du fichier = manifeste = filigrane. Aucun numéro de version en dur dans les libellés visibles. `tests/test_version_concordance.py` le vérifie : lance-le.
5. **Documentation.** Mentionne la version de dashboard dans `CHANGELOG.md`, `readme.md`, `MANUEL.md` et `JOURNAL_VERSIONS.md`, et rappelle qu'un dashboard déjà installé garde l'ancien affichage tant qu'il n'est pas régénéré.
6. Si le rendu n'a pas pu être vérifié dans un navigateur, dis-le dans la réponse au lieu de l'affirmer.

## Fichiers obsolètes

Ne supprime pas les fichiers inutiles : déplace-les avec `git mv` dans `trash/` et ajoute une ligne dans `trash/LISEZMOI.md` (nom du fichier et raison).
