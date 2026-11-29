# Audit croisé : 7 agents spécialistes, un par domaine (V1.7.708)

Sept agents de lecture seule (modèle léger), un par domaine (boucle EMS, tarification et prix, boiler et chauffage, comptabilité, machines et planificateur, batterie/VPP/V2H/VE, santé/configuration), ont chacun écrit le contrat de leur moteur (ce qu'il lit, écrit et commande), puis cherché les failles de leur domaine et les incohérences avec les autres domaines. Les 35 anomalies déjà connues ([`ANOMALIES.md`](ANOMALIES.md)) étaient exclues.

**Méthode et limites.** Les failles viennent de la lecture du code. L'agent « comptabilité » a rejoué le ledger, l'agent « trading » a exécuté ses scénarios avec le code réel et l'agent « tarif » a testé des modules purs hors dépôt. Les points marqués *conditionnel* dépendent d'une saisie ou d'un format de capteur réel, non vérifiés. Rien n'a été essayé dans Home Assistant en fonctionnement. Les croisements avec les domaines « tarif » et « trading » sont incomplets pour les agents « machines », « boiler » et « santé » (leurs fichiers sont arrivés après coup).

## Statut

| # | Faille | Statut |
|---|---|---|
| 1 | Réserve batterie virtuelle de 0 à 9 % acceptée par le formulaire, refusée par la validation, constructeur sans garde : intégration entière hors ligne | **Corrigée (V1.7.709)** : réserve ramenée dans [SoC min, SoC max] ; une configuration invalide désactive le module au lieu de bloquer l'intégration |
| 2 | Aucun cycle anti-légionelle (ECS à 43-45 °C, 65 °C seulement par opportunisme solaire) | **Traitée (V1.7.709)** : nouvel interrupteur « Anti-légionelle », voir CHANGELOG |
| 3 | Sécurité 50 °C avec boost 65 °C : chauffe coupée à 50 °C puis alerte critique « Coupez l'alimentation » | **Corrigée (V1.7.709)** : confort et boost sont plafonnés à « sécurité − 2 °C » (saisie, rechargement, profils) ; la sécurité n'est jamais relevée |
| 4 | Prix : unité non contrôlée (€/MWh, c€/kWh) et signe d'export inversé avec « négatif = rémunération » | **Corrigée (V1.7.709)** pour les capteurs lus par `prices()` (courant, suivant, injection, HP, HC, min/max/moyenne). Les séries de prévision ne sont pas converties |
| 5 | Changement d'heure : arithmétique sur l'heure murale (15 s comptées 3 615 s ; +1 kWh à 1 kW) | **Corrigée (V1.7.709)** pour la comptabilité, la série au quart d'heure, les actifs virtuels et les durées des planificateurs. Prochain passage : 28/03/2027. Reste à traiter : voir « Non corrigé » |
| 6 | Trou de mesure : puissance d'arrivée intégrée sur tout le trou | Ouverte |
| 7 | Économies fantômes (« géré » = régulation active, même en Manuel) ; manque VE compté comme économie | Ouverte |
| 8 | Comptabilité et actifs virtuels sur le chemin critique de la décision de chauffe | Ouverte |
| 9 | Limite de 5 kW du planificateur sans lien avec le disjoncteur (aussi utilisée par la chauffe HC parallèle) | Ouverte |
| 10 | Seuil de disjoncteur surestimé de √3 si 400 V est saisi en triphasé (*conditionnel*) | Ouverte |
| 11 | Cycle machine coupé quand l'état du cycle est perdu ; protection expirée sans contrôle de la puissance | Ouverte |
| 12 | `network_policy` = Compensation par défaut : la règle Éco « pas d'achat HP » est inactive | Ouverte |

## Autres failles relevées (un seul agent, par domaine)

- **Boucle EMS** : V2H allumé/éteint à chaque trame sans hystérésis ; exception V2H qui laisse le chargeur allumé ; retry de chauffe non bloqué par le délestage (*conditionnel*) ; `_pri_task` jamais affecté ; watchdog de 2 s qui reconstruit les données ; option « négatif = rémunération » qui bride la réinjection payée.
- **Boiler** : chemin dynamique v2 démarrant sous 43 °C et s'arrêtant à 43,0 °C sans cycle minimum ; plafond de 70 % sans garde de dernier départ en Day-Ahead ; mode Manuel sans ordre ni restauration de consigne ; PAC air/air rallumée sans contrôle de saison ; garde de puissance du groupe ouverte en cas de défaut.
- **Tarif** : « aujourd'hui/demain » découpés sans conversion de fuseau (*conditionnel*) ; extrapolation de la dernière valeur au-delà de la courbe dans le pilote réel ; statut de prix mélangeant prix final et brut ; trou de courbe = prix du créneau suivant ; planificateur Day-Ahead sans effet sur les démarrages.
- **Comptabilité** : contrat changé en cours de mois rejoué sur tout le mois ; série écrite avec 30 min de retard (pointe perdue en cas d'arrêt brutal) ; réinjection inconnue valorisée à 0.
- **Machines** : apprentissage biaisé (durée +10 min, puissance diluée) ; échéance manquée sans signal ; interrupteur « Gestion » qui revient seul après 24 h ; capteur indisponible lu comme 0 W.
- **Trading** : usure absente du bilan ; durée de période = trames × 5 s ; prix absent = 0 € sans alerte ; valeur `inf` sur un capteur qui lève une erreur dans la trame EMS.
- **Santé** : `ACTIONNEUR_ECHEC` qui peut rester levée ; `ENTITE_INTROUVABLE` limitée à 4 entités ; bornes absentes pour une trentaine de clés de profil ; mode inconnu replié sur Éco ; migration v171 non idempotente.

## Erreurs relevées dans la documentation

`01_boucle_ems.md` : minuterie du watchdog de 2 s (pas 30 s) et délai d'ACK de 1,5 × la période (pas 5 ×). `06_comptabilite.md` décrit la comptabilité comme « observatrice » alors qu'elle est sur le chemin critique (point 8). `02_boiler_et_modes.md` affirme que « pas d'achat HP » est actif par défaut (point 12).

## Non corrigé dans le lot V1.7.709

- Point 5 : les sites restants de `planner` (`flexible_load_planner.py`, `bihoraire_planner.py`) et les fenêtres horaires locales des planificateurs n'ont pas été revus ; seules les durées et additions de `dynamic_planner.py` et `dynamic_scheduler.py` utilisent le temps réel.
- Point 4 : les séries de prévision de prix ne sont pas converties en €/kWh ; seul le point courant l'est.
