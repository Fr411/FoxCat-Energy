# Manuel de configuration FoxCat Energy

Ce manuel vous guide **pas à pas**, de l'installation à la mise en route de la régulation. Pour comprendre comment FoxCat fonctionne, lisez le [README](readme.md).

**Durée prévue** : 30 à 60 minutes pour l'installation, puis quelques jours d'observation avant de tout automatiser.

---

## Sommaire

1. [Avant de commencer](#1-avant-de-commencer)
2. [Installer l'intégration](#2-installer-lintégration)
3. [Assistant d'installation](#3-assistant-dinstallation)
4. [Premier contrôle, régulation à l'arrêt](#4-premier-contrôle-régulation-à-larrêt)
5. [Le menu de configuration](#5-le-menu-de-configuration)
6. [Régler la tarification](#6-régler-la-tarification)
7. [Configurer les équipements](#7-configurer-les-équipements)
8. [Protéger le raccordement](#8-protéger-le-raccordement)
9. [Prévisions et IA](#9-prévisions-et-ia)
10. [Activer la régulation, étape par étape](#10-activer-la-régulation-étape-par-étape)
11. [Installer les dashboards](#11-installer-les-dashboards)
12. [Profils de réglages](#12-profils-de-réglages)
13. [Dépannage](#13-dépannage)
14. [Retour arrière](#14-retour-arrière)

---

## 1. Avant de commencer

### Matériel et accès

- Home Assistant **2025.1.0 ou plus récent**.
- Un capteur de **puissance réseau signée** (W) au point de raccordement : un seul capteur qui est positif au prélèvement et négatif à la réinjection (ou l'inverse).
- Un capteur de **production photovoltaïque** instantanée (W).
- Selon ce que vous voulez piloter : le thermostat du boiler, les prises des machines, les quatre relais RRCR de l'onduleur.

### Ce qu'il faut savoir sur votre contrat

Notez ces informations avant de lancer l'assistant :

| Question | Où la trouver |
|---|---|
| Contrat fixe, variable ou dynamique ? | Votre contrat ou votre facture |
| Tarif réseau : mono-horaire, bi-horaire ou « Impact » ? | Facture, rubrique distribution |
| Prix du kWh (HP et HC si bi-horaire), prix de réinjection | Facture ou fiche tarifaire |
| Vos prix incluent-ils réseau, taxes et marge (« tout compris ») ? | Fiche tarifaire |
| Région (Wallonie, Flandre, Bruxelles) | Votre adresse |
| Terme capacitaire et redevance prosumer | Facture du gestionnaire de réseau |
| Calibre du disjoncteur (A) et nombre de phases | Tableau électrique |

### Précautions

- **Désactivez** les automatisations existantes qui commandent les mêmes équipements, sinon les commandes se contrarient.
- Prévoyez de laisser la régulation à **l'arrêt** lors du premier contrôle (étape 4).
- Vous pouvez tout modifier plus tard : rien n'est définitif.

---

## 2. Installer l'intégration

### Avec HACS (recommandé)

1. Dans HACS, ouvrez **Intégrations**, puis le menu **⋮ → Dépôts personnalisés**.
2. Ajoutez `https://github.com/Fr411/FoxCat-Energy` avec la catégorie **Intégration**.
3. Cherchez **FoxCat Energy**, installez-le.
4. **Redémarrez Home Assistant** complètement.

### À la main

1. Copiez le dossier `custom_components/foxcat_energy` dans `/config/custom_components/foxcat_energy`.
2. Redémarrez Home Assistant.

### Mise à jour depuis une version précédente

Mettez à jour via HACS, redémarrez, puis ouvrez **Paramètres → Appareils et services → FoxCat Energy → Configurer** et passez en revue **Tarification**. Vos `entity_id` sont conservés. Une installation existante garde son comportement : les nouveautés (prix tout compris, coûts réseau…) sont à activer volontairement.

---

## 3. Assistant d'installation

**Paramètres → Appareils et services → Ajouter une intégration → FoxCat Energy.**

L'assistant se déroule dans cet ordre : **Contrat → Réseau → Prix → Sources → Boiler → Onduleur → Machines → (Tarification dynamique) → IA**. Chaque étape peut être laissée vide quand elle est facultative.

### Étape 1/3 : Contrat

| Champ | Choix |
|---|---|
| **Type de contrat** | *Prix fixe ou variable* (vous saisissez vos prix ou lisez des capteurs) ou *Dynamique* (prix horaire ou au quart d'heure) |
| **Région** | Wallonie, Flandre, Bruxelles ou Autre |

La région sert uniquement à préselectionner les tarifs du comparateur. **Elle ne modifie aucun prix.**

### Étape 2/3 : Réseau

| Champ | Choix |
|---|---|
| **Structure du tarif de réseau** | *Mono-horaire* (un prix), *Bi-horaire* (heures pleines / creuses) ou *Impact* (ECO / MEDIUM / PIC) |
| **Mes prix sont « tout compris »** | À cocher si le prix saisi ou lu contient déjà le réseau, les taxes et la marge du fournisseur |

> **Cochez « tout compris » dans le doute ?** Non : cochez-la seulement si c'est vrai. Si votre prix est un prix d'énergie nu et que vous cochez la case, FoxCat n'ajoutera pas les coûts de distribution et sous-estimera vos coûts. Inversement, si votre prix est déjà tout compris et que la case est décochée, FoxCat les comptera deux fois. Un prix lu depuis une intégration « tout compris » (par exemple le champ `all_in` de Luminus Dynamic) se coche.

La structure du réseau est **indépendante** du contrat : on peut avoir un contrat fixe avec un réseau bi-horaire, ou un contrat dynamique avec un réseau Impact.

### Étape 3/3 : Vos prix

*(Cette étape est sautée pour un contrat dynamique.)*

1. **Source des prix** : *Je saisis mes prix* ou *Je lis mes prix depuis des capteurs*.
2. Selon la structure choisie :

| Structure | Saisie manuelle | Capteurs |
|---|---|---|
| Mono-horaire ou Impact | Prix d'achat (€/kWh), prix de réinjection (facultatif) | Capteur du prix d'achat, capteur de réinjection (facultatif) |
| Bi-horaire | Prix HP, prix HC, prix de réinjection (facultatif) | Capteur HP, capteur HC, capteur de réinjection (facultatif) |

Le **prix de réinjection** est facultatif : laissez-le vide s'il n'est pas valorisé.

### Sources énergétiques

| Champ | Explication |
|---|---|
| **Nom de l'installation** | Nom visible, par exemple « Maison » |
| **Puissance réseau signée** | Votre capteur de puissance au compteur (W) |
| **Convention du signe réseau** | *+ prélèvement / − réinjection*, ou l'inverse. **Vérifiez-la** : tirez de l'électricité depuis le réseau (allumez une bouilloire) et regardez si la valeur monte |
| **Production photovoltaïque** | Votre capteur de production (W) |

Sections facultatives :

- **Protection du raccordement** : activer le délestage, calibre du disjoncteur (A), tension nominale. Laissez à 0 pour renseigner plus tard (voir [§ 8](#8-protéger-le-raccordement)).
- **Avancé** : puissance réseau de secours (utilisée seulement si la source principale se fige) et **mode développeur** (laissez désactivé).

### Boiler

*Facultatif : laissez vide si vous n'avez pas de chauffe-eau à piloter.*

| Champ | Explication |
|---|---|
| **Thermostat du boiler** | L'entité `climate` que FoxCat commande |
| **Température de référence** | Sonde d'eau du boiler |
| **Puissance du boiler** | Capteur de puissance (confirme l'état physique, alimente la comptabilité) |
| **État physique** | Capteur binaire marche/arrêt, référence de cycle |
| **Température résistance / sécurité** | Sonde au plus près de la résistance. Au-dessus de **68 °C**, toute chauffe est interdite |
| **Modèle thermique** | Volume (L), puissance de la résistance (W), température d'eau froide (15 °C par défaut). Servent uniquement à l'arbitrage en tarification dynamique |

### Onduleur

*Facultatif : seulement si votre onduleur se pilote par RRCR.*

- **Relais PRI L1 à L4** : les quatre entrées de commande RRCR, dans l'ordre des bits.
- **Retour réel L1 à L4** (facultatif) : l'état réel des quatre relais renvoyé par votre contrôleur (ex. LOGO NQ9 à NQ12), dans le même ordre que les relais. Active l'**ACK LOGO** et la **disponibilité de la commande**.
- **LOGO en ligne** (facultatif) : capteur binaire de connexion du contrôleur (`on` = en ligne). Hors ligne ou indisponible, FoxCat ne commande plus l'onduleur.
- **Puissance réelle de l'onduleur en direct** (facultatif) : télémétrie rapide, purement informative.

### Machines

Déclarez ici le **lave-linge**, le **sèche-linge** et le **lave-vaisselle** (prise de commande, capteur de puissance, plages). Vous pourrez en ajouter d'autres, et régler les cycles, plus tard dans le menu **Équipements → Machines**.

**Durée du cycle (1.7.712).** Saisissez la durée **minimum** du programme (par exemple 60 min pour un sèche-linge). Après au moins 3 cycles mesurés, FoxCat utilise la durée apprise si elle est comprise entre 70 % et 150 % de votre valeur (jamais moins que votre minimum) ; au-delà, il garde votre valeur. Cette durée fixe aussi la fin prévue du cycle protégé. La comparaison est visible dans l'attribut `cycle_duration` de l'état des machines.

### Tarification dynamique

*(Uniquement pour un contrat dynamique.)* Indiquez les entités de votre fournisseur de prix :

| Champ | Explication |
|---|---|
| **Prix actuel** | Prix d'achat « tout compris » du quart d'heure ou de l'heure en cours |
| **Prix heure suivante** | Prix de la période suivante |
| **Prix de réinjection** | Valeur de la réinjection |
| **Convention de signe réinjection** | Positif = rémunérateur |

Sections : **statistiques journalières** (minimum, maximum, moyenne d'aujourd'hui et de demain), **séries de prix futurs** (courbes du jour et du lendemain), **stratégie**.

### IA

Facultatif : un **agent IA** (AI Task) de Home Assistant, vos capteurs de **prévision solaire** (Forecast.Solar) et, depuis la 1.7.707, une **entité météo** (champ « Entité météo (conseil) », par exemple celle de votre maison). Sans IA, FoxCat garde un fonctionnement déterministe ; sans entité météo, il n'y a simplement pas de conseil météo.

À la fin, l'intégration est créée. **La régulation n'est pas encore active.**

---

## 4. Premier contrôle, régulation à l'arrêt

Avant de laisser FoxCat commander quoi que ce soit :

1. Ouvrez **Paramètres → Appareils et services → FoxCat Energy**. Vous voyez **13 appareils** : Mesures et sources, Tarification, Planificateur, Onduleur, Boiler, Chauffage, Machines, Machine Learning, Batterie et VE, Protection, Prévisions et IA, Santé et alertes, Système. Les entités sont reclassées au premier redémarrage après la mise à jour ; leurs `entity_id` ne changent pas.
2. Vérifiez que l'interrupteur **« Régulation FoxCat active »** est sur **OFF**.
3. Dans l'appareil **Mesures et sources**, comparez les valeurs avec votre compteur :
   - la consommation de la maison est cohérente ;
   - le prélèvement monte quand vous consommez, la réinjection monte quand le soleil dépasse la consommation. Si c'est inversé, corrigez la **convention de signe**.
4. Dans **Tarification**, vérifiez que le **prix d'achat actif**, la **période** (HP/HC) et le **statut du prix** correspondent à votre contrat.
5. Dans **Système**, regardez les capteurs de diagnostic : aucune erreur persistante.
6. Laissez tourner **quelques heures à quelques jours**. Le comparateur de tarifs a besoin de quelques heures de mesure pour afficher des chiffres.

---

## 5. Le menu de configuration

**Paramètres → Appareils et services → FoxCat Energy → Configurer.**

| Entrée | Contenu |
|---|---|
| **Mesures et sources** | Puissance réseau, production PV, convention de signe, source de secours |
| **Tarification** | Contrat et réseau, entités de prix dynamiques, prix HP/HC, coûts réseau et prosumer, publication des prix, comparateur |
| **Équipements** | Onduleur, Boiler, Chauffage, Machines, Batterie et VE |
| **Protection** | Délestage et protection du raccordement |
| **Prévisions et IA** | Prévisions solaires et agent IA |
| **À propos du fonctionnement** | Rappel des briques (énergie, EMS, bus, métronome, diagnostic, apprentissage) |
| **✓ Enregistrer et quitter** | Applique et enregistre |

> **Important** : les modifications restent **en mémoire** tant que vous n'avez pas choisi **« Enregistrer et quitter »**. Fermer la fenêtre avant les annule. Un avertissement s'affiche en tête de menu tant que des changements ne sont pas enregistrés.

Chaque sous-menu propose un retour au menu principal. Vider un champ d'entité est bien enregistré.

---

## 6. Régler la tarification

**Configurer → Tarification.**

### 6.1 Contrat et réseau

L'écran **Contrat et réseau** écrit ensemble la source, la structure, le régime et le profil de distribution, pour qu'ils restent cohérents.

1. **Source des prix** : *Contractuelle / fixe*, *Variable via entités Home Assistant*, *Intégration externe* ou *Dynamique Day-Ahead*.
2. **Structure du tarif de réseau** : mono-horaire, bi-horaire ou Impact.
3. **Mes prix sont « tout compris »** : voir l'avertissement de l'[étape 2/3](#étape-23--réseau).
4. **Réinjection** (politique réseau) :
   - *Compensation* : la réinjection compense le prélèvement ;
   - *Injection tarifée* : vendue au prix de réinjection ;
   - *Injection non valorisée* : ne rapporte rien, FoxCat cherche à l'éviter ;
   - *Zéro injection* : FoxCat vise une injection nulle.
5. Prix saisis, **seulement avec « Prix saisis à la main »** : prix d'achat unique (mono et Impact), prix HP et HC (bi-horaire), prix de réinjection.

**Les listes de Home Assistant suivent le menu.** Dans l'appareil **Tarification**, les listes « Source du prix », « Structure tarifaire », « Régime Tarifaire », « Profil distribution Belgique » et « Structure (Si Dynamique) » modifient les mêmes deux choix que cet écran (contrat et structure du réseau) et mettent à jour toutes les autres clés. Vous pouvez donc changer de tarif d'un côté ou de l'autre : le résultat est identique, et le menu reflète toujours l'état des listes.

- « Source du prix » : Contractuelle / fixe, Variable via entités Home Assistant, Dynamique Day-Ahead.
- « Structure tarifaire » : Simple, Bi-horaire ou Impact, avec tous les contrats.
- « Régime Tarifaire » : *Mono-horaire* et *Bi-horaire (HP/HC)* passent le contrat en non dynamique ; *Mono-horaire* remet la structure à Simple (pour Impact, utilisez « Structure tarifaire »).

> **Si vous aviez une automatisation** qui sélectionnait « Bihoraire » ou « Dynamique » dans « Source du prix » : ces choix n'existent plus. Utilisez « Régime Tarifaire » (Bi-horaire (HP/HC) ou Dynamique).

### 6.2 Prix et plages HP/HC

Pour un tarif bi-horaire : prix d'achat et de réinjection, et **plages** des heures creuses. Le tarif actif se choisit ensuite avec le sélecteur **« Régime tarifaire »** de FoxCat ; ces réglages peuvent être préparés à l'avance.

### 6.3 Entités de prix dynamiques

Les entités de prix actuel, prix suivant, réinjection et séries, comme dans l'assistant. Réglages de stratégie utiles :

| Réglage | Effet | Défaut |
|---|---|---|
| Position « favorable » | Un prix est favorable s'il est dans les x % les plus bas de l'horizon | 30 % |
| Durée favorable maximale | Nombre d'heures favorables retenues | 4 h |
| Charge réseau si prix négatif | Autorise le boiler à charger quand le prix est négatif | Activé |

### 6.4 Coûts réseau et prosumer

Ces coûts dépendent de **votre gestionnaire de réseau**, pas de votre fournisseur. Reprenez les montants de votre facture ; à l'installation, la Flandre et Bruxelles proposent des moyennes du guide des tarifs à remplacer.

| Champ | Utilisation |
|---|---|
| **Terme capacitaire** | *Aucun*, *Forfait annuel* (Bruxelles) ou *Pointe mensuelle* (Flandre) |
| Forfait capacitaire annuel | Avec « Forfait annuel » |
| Prix par kW de pointe | Avec « Pointe mensuelle » (montant annuel par kW). La pointe facturée est la **moyenne des pointes mensuelles** (12 mois au plus) ; FoxCat la mémorise et la reconstitue au démarrage |
| Puissance minimale facturée | Avec « Pointe mensuelle » : 2,5 kW en Flandre, appliqués à **chaque mois** avant la moyenne |
| **Redevance prosumer annuelle** | Redevance pour les panneaux solaires, ramenée à l'année |
| Contrôles (facultatifs) | Entités de l'intégration de prix : coût capacitaire, pointe mensuelle, coût prosumer. Elles servent de **vérification** et ne s'additionnent pas |

Résultat : le capteur **« Coûts réseau • Ce mois »**.

### 6.5 Publication des prix

Pour que FoxCat relise les prix dès que ceux du lendemain sont publiés :

1. **Entité de publication** : un capteur binaire (déclenche en passant à *on*) ou un capteur d'horodatage (déclenche à chaque changement), par exemple « prix de demain disponible » de Nord Pool.
2. **Service de relecture** (facultatif) : au format `domaine.service`, par exemple `be_electricity_prices.refresh`. Appelé au plus **une fois toutes les 10 minutes**.

### 6.5 bis Coupure Internet : rien à configurer

Avec une source de prix **Dynamique Day-Ahead** ou **Intégration externe**, FoxCat garde automatiquement en mémoire les prix reçus. Aucun réglage n'est nécessaire.

1. Ouvrez le capteur **« Flux de prix (en ligne / tampon local) »** de l'appareil Tarification.
2. Lisez son état : `EN_LIGNE` (tout va bien), `TAMPON` (Internet coupé, FoxCat continue avec les prix mémorisés jusqu'à `buffer_until`), `DEGRADE` (tampon épuisé), `LOCAL` (contrat fixe : aucune connexion nécessaire).
3. En `DEGRADE`, le boiler dynamique chauffe seulement jusqu'à 45 °C sur le réseau, sans BOOST réseau. Les machines différées attendent le retour des prix.
4. Pour tester : coupez l'entité de prix (désactivez-la) un court instant et vérifiez le passage à `TAMPON`. Réactivez-la : l'état revient à `EN_LIGNE`.

La prévision solaire en ligne et la tâche IA ne fonctionnent pas hors ligne. La comptabilité compte 0 € d'achat tant qu'aucun prix n'existe.

### 6.5 ter Mode Backup (Internet coupé)

Le mode Backup est actif par défaut.

1. Ouvrez l'appareil **Système** : les capteurs **« Internet en ligne »** et **« Mode Backup actif »** y sont créés.
2. Réglez la durée de coupure avant déclenchement (**« Backup : durée de coupure avant déclenchement »**, 2 minutes par défaut) : une micro-coupure plus courte ne déclenche rien.
3. Pour désactiver le mode : coupez **« Mode Backup si Internet coupé »**.
4. Pour tester : débranchez le routeur plus longtemps que la durée réglée. Vérifiez que « Internet en ligne » passe à *hors ligne*, que les prises machines restent alimentées et que le boiler est coupé. Rebranchez : au bout d'environ une minute, les prises reprennent leur état d'avant la coupure.
5. L'attribut `prises_memorisees` du capteur « Mode Backup actif » montre l'état enregistré.

En Backup, le **boiler est coupé** : l'eau chaude n'est plus chauffée tant qu'Internet est absent. Reste actif : le délestage du disjoncteur. En mode **Manuel**, ou si la régulation est coupée, FoxCat ne commande rien : seul le capteur signale la coupure.

### 6.5 quater Alertes de panne

Les alertes sont actives par défaut, sans réglage.

1. Dans l'appareil **Système**, le capteur **« Santé FoxCat (alertes de panne) »** vaut `OK`, `MAJEUR` ou `CRITIQUE`. Ses attributs listent chaque alerte avec sa cause et l'heure de début. Dans le dashboard tablette 1.9.0, un bandeau sous la barre de navigation de l'Accueil liste titre et cause de chaque alerte (il n'apparaît que s'il y en a). Dans le dashboard mobile 1.9.0, la tuile « Santé FoxCat » affiche pour chaque alerte son titre puis sa cause (jusqu'à 4 alertes) ; après la mise à jour, régénérez le dashboard pour la voir.
2. Home Assistant affiche une notification (cloche) par alerte, retirée quand la panne est levée.
3. Pour recevoir un message sur le téléphone : importez `docs/automations/alerte_panne_foxcat.yaml` dans Paramètres → Automatisations, et remplacez `notify.mobile_app_mon_telephone` par votre service de notification.
4. Pour couper les notifications : interrupteur **« Alertes de panne FoxCat (notifications) »**. Les capteurs restent.
5. Test : désactivez le capteur de puissance réseau pendant plus de 2 minutes : l'alerte **« FoxCat ne reçoit plus les mesures »** apparaît, puis disparaît une minute après le retour du capteur.

6. **Journal des erreurs (1.7.711).** Le capteur **« Journal des erreurs FoxCat (global) »** (appareil Santé et alertes) et un capteur **« Journal des erreurs … »** par moteur (Boiler, Onduleur, Machines, Mesures EMS, Tarification, Système, dans l'appareil correspondant) gardent l'historique des pannes. L'état affiche la dernière entrée (« Aucune erreur » sinon) ; ouvrez l'entité et lisez l'attribut `entrees` pour la liste (heure, code, gravité, apparu/résolu, texte). Le journal survit à un redémarrage. Non affiché dans les dashboards.

Une alerte ne signale qu'une panne (capteur, commande, connexion). Un mauvais réglage ou un mauvais choix économique ne déclenche rien.

### 6.6 Comparateur de tarifs

1. **Modèles** : ajoutez des modèles belges prédéfinis (Wallonie mono, bi-horaire 2026, Impact). Un modèle ajoute un tarif avec des **prix de départ** : modifiez-les ensuite dans le JSON.
2. **Tarifs (JSON)** : liste de tarifs, modifiable et copiable d'une installation à l'autre. Un tarif présent ici l'emporte sur le modèle du même identifiant. Les identifiants **`active`** et **`contract`** sont réservés.

Les tarifs « actuel » et « contrat saisi » sont ajoutés automatiquement. Vous obtenez les capteurs **« Comparateur de tarifs • Aujourd'hui »** et **« • Ce mois »**.

> Le comparateur compare **à comportement constant** : il rejoue la consommation mesurée sur chaque tarif, sans rejouer le pilotage de FoxCat.

---

## 7. Configurer les équipements

**Configurer → Équipements.**

### 7.1 Boiler

Mêmes champs que dans l'assistant, plus les réglages de comportement dans les entités de l'appareil **Boiler** :

| Entité | Rôle | Défaut |
|---|---|---|
| Boiler géré par FoxCat | Interrupteur général du pilotage | — |
| Boiler autorisé en heures creuses | Autorise la chauffe réseau en HC | — |
| Boiler : attendre le dernier failback en HC | Laisse la priorité au solaire avant de chauffer sur le réseau | Activé |
| Marge de sécurité failback | Marge avant l'échéance | 30 min |
| Vitesse de chauffe / de refroidissement du boiler | Servent à calculer le dernier moment pour démarrer en HC ; réduisez la vitesse de chauffe si votre ballon chauffe plus lentement | 10 / 0,5 °C/h |
| Durée maximale d'une commande forcée du boiler | Au-delà, FoxCat reprend la main (retour en automatique) ; 0 = illimitée. La marche forcée s'arrête de toute façon quand l'eau atteint la température confort | 6 h |
| Température reprise / confort / boost / sécurité | Seuils de chauffe | 43 / 45 / 65 / 68 °C |
| Cycle minimum | Durée mini d'un cycle | 120 s |
| Puissance chauffe-eau | Puissance nominale | 1 800 W |
| Anti-légionelle : programmer un cycle (heures creuses) | Arme **un** cycle ; se désarme tout seul à la fin | Coupé |
| Anti-légionelle : température du cycle | Consigne du cycle (60 à 70 °C) | 65 °C |
| Anti-légionelle : maintien minimum | Durée passée à la consigne (jamais moins de 60 min) | 60 min |
| Agressivité solaire Bihoraire | **Inactif** : sans effet dans cette version | — |

**Conseils** : placez la sonde de sécurité au plus près de la résistance ; ne montez jamais le seuil de sécurité au-dessus de ce que supporte votre chauffe-eau. Depuis la 1.7.709, les consignes de confort et de boost sont automatiquement ramenées à « sécurité − 2 °C » si vous baissez la sécurité (la sécurité elle-même n'est jamais relevée).

**Cycle anti-légionelle (1.7.709).** Il ne se fait **qu'en heures creuses**, avec un contrat bi-horaire :
1. Vérifiez que la sécurité thermique est au moins à 67 °C (défaut : 68 °C), sinon le cycle à 65 °C est refusé et la raison s'affiche.
2. Activez **« Anti-légionelle : programmer un cycle (heures creuses) »**. Rien ne chauffe avant les prochaines heures creuses : le cycle apparaît alors dans le Planificateur (voie « Anti-légionelle », début et fin estimés).
3. En heures creuses, le boiler chauffe jusqu'à la température du cycle, puis la maintient au moins 60 minutes.
4. À la fin, l'interrupteur se coupe tout seul. Relancez-le quand vous voulez un nouveau cycle (par exemple une fois par semaine).
Si les heures creuses se terminent avant la fin du maintien, il repart de zéro à la plage suivante. Le cycle est suspendu en mode Manuel ou si la régulation est arrêtée. **Non essayé sur un boiler réel** : surveillez le premier cycle.

### 7.2 Onduleur (PRI / RRCR)

1. Renseignez les **quatre relais** L1 à L4 dans le bon ordre.
2. Ajoutez, si vous l'avez, le **capteur de puissance live**.
3. Si votre contrôleur renvoie l'état réel de ses relais (ex. LOGO), renseignez les quatre **« Retour réel L1 à L4 »**. Contrôlez ensuite dans l'appareil **Onduleur** : **« Onduleur • Disponibilité commande »** doit indiquer `DISPONIBLE` et **« ACK LOGO (retour relais) »** `OK` après une commande. `FAILED` : le relais n'a pas suivi la commande ; `INDISPONIBLE` ou `ABSENT` : le retour est illisible (contrôleur, Node-RED ou liaison coupés). Sans retour configuré, ces capteurs restent à `NON_CONFIGURE` et rien ne change. **Garde LOGO** : si le LOGO n'est pas `on` ou si le retour est illisible (`INDISPONIBLE`), FoxCat ne prend plus de décision PRI et n'envoie plus de commande (raison de garde `logo_indisponible`, statut de l'actionneur `BLOQUE_LOGO`) ; l'onduleur reste au dernier niveau atteint. Les commandes reprennent d'elles-mêmes dès que le retour redevient lisible. Un écart seul (`DEGRADE`) ne bloque rien. **Avant de renseigner un champ, vérifiez qu'il est bien `on`/`off` et non `unavailable`** : une entité indisponible bloque les commandes. Pour reprendre la main : « Libérer l'onduleur à 100 % » (non soumis à la garde) ou videz les champs « Retour réel » et « LOGO en ligne ».
4. Activez **« Réduction de puissance onduleur »** seulement après vérification (étape 10).

**Commande manuelle depuis le dashboard 1.8.0 (vue Onduleur).**

1. Passez l'EMS en **Manuel** (sélecteur Mode EMS). Sinon la commande est verrouillée : FoxCat reprendrait la main et écraserait votre réglage.
2. Les boutons **100 % à 0 %** et **Libérer** envoient la combinaison complète des quatre relais. FoxCat relit le code et publie l'**ACK RRCR** : c'est le moyen le plus sûr.
3. Les **contacts L1 à L4** ouvrent ou ferment un relais (confirmation demandée). Un bandeau indique si la combinaison obtenue existe dans la table ; l'onduleur peut ignorer une combinaison hors table.
4. Le code se lit **L4 L3 L2 L1** : `1000` veut dire L4 fermé, `0110` L3 et L2 fermés.
5. Retour arrière : bouton **Libérer** (100 %), ou repassez l'EMS en Éco ou Confort.

Le bouton **« Libérer l'onduleur à 100 % »** annule toute réduction : c'est votre retour arrière immédiat. Pour retirer le retour réel, videz les quatre champs « Retour réel » : FoxCat revient au comportement précédent.

### 7.3 Machines

**Prise toujours alimentée et démarrage différé (1.7.713).** Option « Prise toujours alimentée (coupée sur démarrage hors heure) », activée par défaut pour le lave-linge (Machines → Modifier → Automatisation). La prise reste allumée en permanence : chargez la machine et lancez le programme quand vous voulez. Si FoxCat détecte un démarrage **hors heure** (plage de la machine fermée ou tarif défavorable), il **coupe la prise** (le démarrage est annulé, aucun cycle n'est protégé) et met la machine « en attente ». La prise est rallumée **à la prochaine heure creuse** (ou au prochain créneau du planificateur) ou **dès que vous appuyez sur « Démarrage utilisateur »** ; la machine reprend alors si elle mémorise son programme après une coupure (à vérifier sur votre appareil), sinon relancez-la. Pendant 15 min après le rallumage, un démarrage n'est plus recoupé. Un cycle déjà commencé n'est jamais coupé. Réglage : si la machine consomme plus de « Puissance de début de cycle » (10 W par défaut) en veille, relevez ce seuil sinon chaque veille est vue comme un démarrage. Retour arrière : décochez l'option (la prise redevient pilotée par plage et tarif comme avant). Le garde-fou n'agit qu'avec la régulation active, hors mode Manuel, et si la gestion de la machine est en Automatique.

**Prises toujours alimentées et programmateur (1.7.714).** Toutes les prises de machines (lave-linge, sèche-linge, lave-vaisselle) restent allumées ; si un démarrage est détecté hors fenêtre, la prise est coupée puis rallumée à la prochaine fenêtre ou sur « Démarrage utilisateur ». Pour désactiver : décochez « Prise toujours alimentée » dans les options de la machine. Programmateur : 1) activez **« Programmateur · activé »** ; 2) saisissez « Terminée pour » (et au besoin « Pas de départ avant ») ; 3) appuyez sur **« Confirmer »** — sans activation ou sans confirmation, rien n'est programmé. Le départ est calculé avec la durée du cycle de la machine (fin souhaitée − durée) et le planificateur montre ce départ et cette fin ; « late » signale une heure qui ne peut plus être tenue. À la fin du cycle, les heures saisies sont effacées. **Programmateur.** Depuis la 1.7.714, la vue **Planificateur** des dashboards 1.9.0 (tablette et mobile ; régénérez le dashboard) contient la carte **« Programmateur des machines »** : saisissez « Terminée pour » (heure de fin souhaitée) puis **Armer** ; le planificateur reçoit l'échéance et la ligne de la machine affiche « Programme · terminée pour … ». Sans programme, la prise est rallumée à la prochaine fenêtre disponible. Sans dashboard : appareil Machines : pour chaque machine, réglez **« Programmateur · prête pour »** (heure à laquelle elle doit avoir fini) et/ou **« pas de départ avant »**, puis appuyez sur **« Programmateur · armer »** (appareil Fonctions utilisateur). Le service `foxcat_energy.program_machine` (`machine_id`, `ready_by`, `start_after`) fait la même chose pour une automatisation. La prise est coupée ; le planificateur reçoit l'échéance et choisit le créneau le moins cher (en bi-horaire sans pilotage, la prochaine heure creuse) ; la prise est rallumée à ce créneau et **au plus tard à « prête pour » − durée du cycle**. Un programme non libéré après 36 h est abandonné. « Programmateur · annuler » (ou `cancel_machine_program`) annule. L'attribut `deferred` de l'état des machines montre l'attente, le programme et le créneau prévu. Refusé pendant un cycle, avec la régulation arrêtée ou en mode Manuel. Lancez le programme sur la machine **avant** d'armer : elle démarre au rallumage de la prise.

Menu **Machines** : *Ajouter*, *Modifier*, *Supprimer*. Supprimer une machine la retire de FoxCat sans supprimer aucune entité Home Assistant.

**Ajouter une machine :**

| Champ | Explication |
|---|---|
| **Nom de la machine** | Par exemple « Pompe de piscine » |
| **Type de machine** | *Switch pilotable* ou *CVC en télémétrie seule* |
| **Prise / relais de commande** | Le switch qui coupe ou autorise la machine |
| **Capteur de puissance** | Obligatoire pour un CVC ; recommandé sinon (comptabilité et détection de cycle) |

Sections : **Automatisation** (gestion automatique, délestable, **prise toujours alimentée**, phase du réseau L1/L2/L3), **Cycle** (détection et protection du cycle), **Mesures**. Si la **gestion automatique est désactivée**, FoxCat n'envoie plus aucune commande à la prise (vous la pilotez vous-même) ; seule une machine « délestable » est encore coupée pendant un délestage du disjoncteur.

**Planificateurs dynamique et bi-horaire.** Deux capteurs de l'appareil Tarification, « Planificateur dynamique » et « Planificateur bi-horaire », montrent le plan de chaque machine (départ prévu, économie attendue, créneau choisi) sans rien commander (état `OBSERVATION`). Pour qu'ils décident du démarrage à la place du planificateur de charges flexibles, activez l'interrupteur « Planificateur dynamique pilote les machines » (tarif dynamique) ou « Planificateur bi-horaire pilote les machines » (tarif HP/HC) ; le capteur passe à `PILOTE`. Réglez aussi, pour chaque machine, ses plages, son échéance et « disponible dès » : un cycle doit tenir entièrement dans une plage et finir avant l'échéance. Le réglage « Planificateur dynamique : stabilité du plan » (5 % par défaut) évite de changer l'heure prévue pour un gain minime. **Boiler pendant un cycle machine** : le boiler continue de chauffer quand une machine tourne s'il est sous le minimum de confort (réglage « Température reprise boiler ») ou en heures creuses (bi-horaire), tant que la charge du disjoncteur le permet (limites « puissance parallèle maximale » et « import réseau » du planificateur). Retour arrière : couper l'interrupteur « Boiler : chauffer en parallèle des machines (HC ou sous le minimum de confort) ». **Mode par machine** : réglez « Mode <machine> » (appareil Machines) sur *Automatique* (planificateur), *Manuel* (vous commandez la prise ; retour en Automatique après 24 h) ou *Arrêt* (prise coupée, aucun départ ; un cycle en cours finit). Retour arrière : repassez en *Automatique*. Une machine dont la gestion était coupée passe en *Manuel* à la mise à jour et revient donc en Automatique après 24 h. **Prises** : quand le plan autorise un départ (début des heures creuses, créneau choisi), la prise de la machine est allumée dans la minute qui suit, sans attendre un autre événement ; en mode Manuel ou régulation arrêtée, rien n'est commandé. Les attributs `socket_state`, `socket_expected` et `socket_sync` du capteur du planificateur permettent de repérer un écart (`ECART`) entre le plan et la prise ; `HORS_PILOTE` signifie que le planificateur n'est qu'en observation.

Bon à savoir :

- Une machine **en cycle n'est jamais coupée** en plein programme.
- Seules les machines marquées **délestables** sont coupées pendant un délestage.
- FoxCat apprend passivement jusqu'à **30 cycles** par machine mesurée, sans influencer ses décisions.
- Un CVC (climatisation, PAC) est **observé** et comptabilisé séparément, jamais commandé.

### 7.4 Chauffage

Menu **Chauffage** :

*(Le « Surplus calculé » vaut réinjection − import − marge de réserve + consommation déjà accordée aux pas en cours : il peut être négatif, et la consommation normale d'une PAC ne compte jamais comme surplus. Il faut donc une vraie réinjection pour obtenir un décalage. Le décalage est recalculé à chaque trame, seulement si la fonction est activée. Pour vérifier : l'attribut `calcule_a` du capteur « Statut » doit avancer d'environ 30 secondes à chaque trame.)*

1. **Réglages du décalage de consigne** : activer la fonction (désactivée par défaut), « uniquement maison vide », entité de présence (`zone.home` par défaut), puissance et limite du groupe de climatisation, règles de calcul (décalage maximal 2 °C, pas 0,5 °C, surplus requis par pas, marge de réserve, délai anti-yoyo 300 s, import maximal 300 W).
2. **Systèmes de chauffage** : ajoutez vos pompes à chaleur (groupe extérieur : puissance, tension, phase ; jusqu'à 5 unités intérieures pour une PAC air/air).
3. **Entités créées par FoxCat** : liste l'`entity_id` réel de chaque entité, sans helper à créer.

**Appliquer le décalage** : FoxCat calcule et publie seulement le décalage. Importez l'automatisation d'exemple [`docs/automations/etage_decalage_vtherm.yaml`](docs/automations/etage_decalage_vtherm.yaml), adaptez les `climate.*` de **Versatile Thermostat**, puis activez-la.

### 7.5 Batterie et véhicule électrique

- **Activer la simulation** (désactivée par défaut) et le **mode shadow**. La simulation **ne commande aucun appareil** et reste isolée du registre réel.
- **Batterie virtuelle** : capacité, puissances de charge et décharge, rendements, réserve.
- **Véhicule virtuel** : capacité, puissance de charge, rendement.
- **Coûts d'usure** (€/kWh) pour l'arbitrage virtuel.
- **V2H physique** (fonction distincte, opt-in) : commande V2H du chargeur, consigne de puissance, état de charge réel du véhicule, puissance maximale, **réserve de mobilité minimale**. N'activez le V2H qu'avec une commande explicitement configurée.

---

## 8. Protéger le raccordement

**Configurer → Protection.** Quand la puissance dépasse un seuil, FoxCat **délestera** les charges non essentielles puis les rétablit.

1. **Activer le délestage haute consommation.**
2. **Raccordement** : régime réseau (MONO / TRI / TETRA), **calibre du disjoncteur** (A), tension nominale, facteur de puissance de l'onduleur, nombre de phases prises en compte.
3. **Seuils** :
   - avec disjoncteur renseigné : déclenchement à **90 %** du disjoncteur (réglable) ;
   - sans disjoncteur : seuil absolu en watts ;
   - **puissance comparée** : *Puissance maison* (par défaut) ou *Import réseau* (évite de délester quand le soleil couvre la charge) ;
   - **réarmement** : toujours au moins 5 % sous le déclenchement.
4. **Actions pendant le délestage** : couper le boiler, couper les machines délestables, libérer l'onduleur, bloquer les nouveaux démarrages flexibles, V2H (cible 80 % du disjoncteur).
5. **Mesures** (facultatives) : tensions réseau et intensités par phase (voir ci-dessous).
6. **Contrôler** : ouvrez le capteur **« Statut délestage haute consommation »** et lisez ses attributs : `base_de_mesure`, `puissance_mesuree_w`, `seuil_declenchement_w`, `seuil_rearmement_w`, `origine_seuil` (disjoncteur ou seuil absolu) et les trames. C'est exactement ce que compare FoxCat ; la carte « Délestage » du dashboard 1.8.0 affiche ces valeurs.

> Exemple : disjoncteur 40 A en monophasé 230 V, soit 9 200 W ; déclenchement à 90 % ≈ 8 280 W.

### Sans capteur d'intensité par phase

C'est le cas si vous n'avez que les tensions (phase-neutre et entre lignes) et une puissance totale. Un disjoncteur déclenche sur la phase la plus chargée : FoxCat ne peut pas la connaître sans courant par phase, mais vous pouvez le rendre plus prudent.

1. **Régime réseau** : *TRI* ou *TETRA*, et **nombre de phases = 3**.
2. **Calibre du disjoncteur** et tension nominale (230 V).
3. Dans **Mesures**, renseignez les capteurs de tension que vous avez : L1, L2, L3 (≈ 230 V) et/ou L1-L2, L2-L3, L3-L1 (≈ 400 V). Un seul groupe suffit : FoxCat déduit l'autre. Laissez vides les intensités L1 à L3.
4. **Coefficient de déséquilibre des phases** : commencez à **1,3**. Il suppose que la phase la plus chargée porte 30 % de plus que la moyenne et abaisse le seuil de délestage d'autant. Exemple : 25 A, 3 phases, 230 V, 90 % → 15 525 W avec K = 1, **11 942 W avec K = 1,3**.
5. **Observez** : ouvrez l'entité **« Charge du disjoncteur principal »** (appareil Protection) et lisez ses attributs : `source_tension` doit valoir `phase`, `line` ou `phase+line` (pas `nominal`), `tension_phase_v` doit être proche de 230 V, et `ecart_tension_phases_pct` donne l'écart entre vos phases.
6. **Ajustez le coefficient** selon vos habitudes. Si un disjoncteur a déjà déclenché alors que le total semblait bas, augmentez-le (1,5 à 2). Si le délestage se déclenche trop tôt, baissez-le. Ne le montez pas en monophasé : il est sans effet.

Les tensions n'indiquent pas quelle phase est la plus chargée : elles rendent le calcul plus juste, mais seul le coefficient couvre un déséquilibre.

---

## 9. Prévisions et IA

**Configurer → Prévisions et IA.**

- Capteurs de **prévision solaire** (Forecast.Solar).
- **Agent IA** (AI Task) : facultatif.
- **Entité météo (conseil)** : facultative, voir « Conseil météo » ci-dessous.
- Interrupteurs : **Analyse prédictive IA**, **Optimisation économique des charges flexibles**, **Prédictif prix dynamique**, **Arbitrage prévision solaire**, **Conseil météo (consultatif)**.

Ces modules sont **consultatifs** : ils conseillent mais ne commandent jamais directement un équipement.

### Bilan du soir sur le téléphone (1.7.715)

Une notification quotidienne sur votre téléphone Android : production, consommation, coût, économies FoxCat, un résumé rédigé par l'agent IA et un graphique de la journée. **Désactivé par défaut.**

1. Installez l'application **Home Assistant Companion** sur le téléphone et connectez-la à votre Home Assistant.
2. Trouvez le nom du service : **Outils de développement → Actions**, tapez `notify` ; repérez `notify.mobile_app_<votre_téléphone>`.
3. **Configurer → Prévisions et IA** : collez ce nom dans **« Bilan du soir · téléphone à notifier »**. Si vous avez déjà choisi l'**Agent IA (AI Task)** (par exemple Google), il est utilisé pour le résumé ; sinon, FoxCat écrit un texte à gabarit.
4. Appareil **Prévisions et IA** : réglez **« Bilan du soir · heure d'envoi »** (18:30 par défaut) et activez **« Bilan du soir sur le téléphone »**. **« Bilan du soir · joindre le graphique »** est activé par défaut : coupez-le pour une notification sans image.
5. **Essai immédiat** : **Outils de développement → Actions → `foxcat_energy.send_daily_report`** envoie le bilan tout de suite, même si l'interrupteur est coupé. Le capteur **« Bilan du soir • Dernier envoi »** indique le résultat (IA ou texte, graphique, erreur éventuelle).

L'agent IA reçoit uniquement les chiffres agrégés de la journée. Le graphique est enregistré dans `config/www/foxcat/` (les trois derniers jours sont conservés) et affiché par l'application via `/local/foxcat/…`. Si le dossier `www` n'existait pas au démarrage de Home Assistant, redémarrez-le une fois. Retour arrière : coupez l'interrupteur « Bilan du soir sur le téléphone » (aucune autre fonction n'en dépend).

### Conseil météo (1.7.707)

1. Dans **Configurer → Prévisions et IA**, choisissez l'**Entité météo (conseil)**, puis **« Enregistrer et quitter »**. Les capteurs apparaissent dans l'appareil **Prévisions et IA** : *Météo • Conseil du jour*, *Conseil boiler*, *Conseil machines*, *Conseil chauffage* et *Fiabilité du conseil (30 jours)*. FoxCat relit la prévision toutes les 15 minutes.
2. **Lisez les conseils sans rien activer** pendant quelques jours. Ils n'agissent sur aucun équipement. Le conseil boiler dit « attendre le soleil » seulement si le ciel est dégagé, si la production solaire estimée (Forecast.Solar) vaut au moins 2 fois l'énergie manquante du boiler et si la confiance atteint 60 % ; en hiver, il dira surtout « chauffer en HC ».
3. Le capteur **Fiabilité du conseil** reste « En apprentissage » pendant 7 jours de production mesurée, puis affiche le pourcentage de jours où la prévision du matin correspondait à la production réelle du soir.
4. **Report du boiler (facultatif, expérimental).** L'interrupteur « Météo : reporter la chauffe réseau du boiler si soleil prévu » est **désactivé par défaut**. Activé, il retarde seulement le *démarrage* de la chauffe réseau en heures creuses quand le conseil est « attendre le soleil » et que l'eau est au-dessus du **plancher** (réglage « Météo : plancher de température du boiler », 38 °C par défaut) ; la **confiance minimale** se règle aussi (60 %). Il ne touche ni aux sécurités, ni à une chauffe en cours, ni au solaire, et il est ignoré en tarif dynamique. Le capteur « Conseil boiler » indique `report_actif` et la raison.
5. Rien ne change dans la frise du planificateur : la carte « Prévision météo · conseil » est affichée **en dessous** (voir section 11).

> Cette fonction n'a pas été essayée dans un Home Assistant en fonctionnement. Si les conseils restent à « Pas de conseil », voir le dépannage.

N'oubliez pas **« Enregistrer et quitter »**.

---

### Foxy (1.7.716, essai)

1. Dans **Configurer → Prévisions et IA**, choisissez l'agent IA (AI Task). Sans lui, Foxy n'affiche que la phrase du moteur.
2. Redémarrez Home Assistant : le capteur « Foxy » et le service `foxcat_energy.ask_foxy` apparaissent.
3. Pour la voir en 3D : ajoutez la ressource (module) `https://cdn.jsdelivr.net/gh/Fr411/FoxCat-Energy@<commit>/tools/foxy-essai/foxy-card.js`, puis une carte `custom:foxcat-foxy-card` sur une vue de test. Il faut un accès à Internet.
4. Touchez Foxy, écrivez votre question, envoyez. Elle conseille, elle ne commande rien.

Retour arrière : supprimez la vue et la ressource.

## 10. Activer la régulation, étape par étape

Procédez **progressivement**, en observant à chaque étape.

| # | Action | À vérifier |
|---|---|---|
| 1 | Laissez **Régulation FoxCat active = OFF** pendant 24 à 48 h | Mesures, prix et période corrects |
| 2 | Choisissez le **Mode EMS : Manuel** | Rien n'est commandé automatiquement |
| 3 | Choisissez le **contrat et la structure** (liste « Source du prix » et « Structure tarifaire », ou l'écran Contrat et réseau) puis la **Politique réseau** | Le prix actif suit bien votre contrat, et les listes de tarif affichent les mêmes valeurs que le menu |
| 4 | Activez **Régulation FoxCat active** (toujours en Manuel) | Aucune erreur de diagnostic |
| 5 | Passez en **Éco** avec seulement **le boiler** géré (« Boiler géré par FoxCat ») | Le boiler chauffe avec le surplus, jamais en HP |
| 6 | Activez la **gestion de chaque machine**, une à la fois | La machine démarre dans la fenêtre prévue, un cycle n'est jamais coupé |
| 7 | Activez **« Réduction de puissance onduleur »** | La puissance de l'onduleur suit les paliers, pas d'oscillation |
| 8 | Activez le **délestage** et le **décalage de chauffage** si voulus | Le délestage réarme proprement |
| 9 | Activez **Optimisation économique / Prédictif prix** | Les décisions sont cohérentes avec la courbe de prix |
| 10 | Comparez quelques jours le capteur **Planificateur dynamique** ou **bi-horaire** (observation) avec ce que font vos machines, puis activez son interrupteur « … pilote les machines » | Départs différés vers les créneaux annoncés, jamais de cycle coupé |

Le mode **Confort** applique la même stratégie boiler et la même réduction de l'onduleur qu'Éco, sécurités conservées (seul le planificateur de charges flexibles se montre moins patient). Le mode **Manuel** suspend le pilotage automatique du boiler, de l'onduleur et des machines (la sécurité thermique reste active) : utile pour reprendre la main.

### Réglages fins

Les seuils du moteur (tolérances ACK, stabilité, watchdog, paliers PRI, import cible, etc.) sont des entités **nombre** dans l'appareil concerné (Onduleur, Système, Tarification). Modifiez-les **un par un** et observez. Gardez les valeurs par défaut tant que tout fonctionne.

> **Entités « inactives »** : certaines entités de réglage n'ont aucun effet dans cette version (agressivité solaire, charge réseau sur prix négatif, plusieurs seuils PRI…). Elles sont créées désactivées, rangées en diagnostic et portent l'attribut `statut: inactif` ; inutile de les régler. Si vous les aviez déjà activées, vous pouvez les désactiver.

---

## 11. Installer les dashboards

> Les dashboards sont facultatifs : FoxCat Energy régule de la même façon sans eux (1.7.712). Si la génération échoue, le moteur démarre quand même et le capteur de version affiche « Non installé ».

### Dashboards générés par FoxCat

FoxCat crée dans `/config/foxcat_energy/` :

- `dashboard.yaml` : tablette / PC ;
- `dashboardmob1.yaml` : mobile.

Les fichiers existants **ne sont jamais écrasés** au démarrage.

1. Fusionnez **une seule fois** le contenu de [`configuration.yaml.snippet`](configuration.yaml.snippet) dans `/config/configuration.yaml` : il déclare les deux dashboards (`foxcat-energy` pour tablette/PC, `foxcat-energy2` pour mobile).
2. Redémarrez Home Assistant.
3. Les dashboards apparaissent dans la barre latérale.

> Ne modifiez **pas** `.storage/lovelace_dashboards` directement.

### Cartes nécessaires

Installez (via HACS, catégorie Interface) : **`button-card`**, **`apexcharts-card`**, **`card-mod`**. Les dashboards 1.8.0 demandent en plus **`vertical-stack-in-card`** ; la version mobile demande aussi **`layout-card`** (masonry-layout) et **`html-template-card`**.

### Dashboard 1.9.0 : vue Planificateur (tablette et mobile)

Choisissez la version **1.9.3 • Tablette** (ou **1.9.3 • Mobile** : tuile « Planificateur » de l'Accueil ; la 1.9.0 reste disponible) dans la liste « Version du dashboard » (une version personnalisée n'est jamais écrasée). L'onglet **Planificateur** de la barre montre : en haut le prix actuel, les prochaines heures creuses (ou la prochaine vallée) et l'économie attendue ; au centre la frise 36 h avec le tarif, puis un couloir par appareil dans l'ordre de priorité (1 Boiler, 2 Lave-vaisselle, 3 Lave-linge, 4 Sèche-linge) ; en bas une carte par appareil avec la décision, le départ prévu et la raison. Zones pointillées = fenêtres autorisées de la machine ; barres pleines = cycle planifié. Quand le cycle anti-légionelle est armé, une voie « Anti-légionelle » (rouge) s'ajoute sous le boiler. Une tuile **« Anti-légionelle · prochain cycle »** (1.7.710) affiche la date et l'heure du prochain cycle, le délai restant, la température et le maintien demandés, le maintien déjà tenu pendant le cycle, « Aucun cycle » quand rien n'est armé, la raison quand il est impossible et la date du dernier cycle terminé. Elle lit le plan bi-horaire : sans contrat bi-horaire, elle n'apparaît pas. Régénérez le dashboard pour la voir. Le capteur affiche « OBSERVATION » tant que l'interrupteur « … pilote les machines » est coupé. La vue est vide (« Planificateur inactif ») avec un contrat à prix fixe. Pour changer l'ordre de priorité, réglez la priorité de chaque machine dans Équipements → Machines (plus la valeur est haute, plus la machine passe tôt).

### Carte « Power Profile » de l'onglet Machines (1.7.715)

En haut de l'onglet **Machines** (dashboards 1.9.0 et 1.9.1, tablette et mobile) : les courbes du jour de la puissance solaire, de la maison, du prélèvement et de la réinjection, puis l'utilisation de chaque appareil en heures pleines et creuses, en **barres** ou en **roue** (deux boutons dans l'en-tête de la carte). Sans donnée, elle affiche « Aucune consommation d'appareil enregistrée aujourd'hui ». Seules les valeurs du jour existent. Régénérez le dashboard pour l'obtenir.

### Version affichée en bas de l'Accueil (1.9.3)

Au pied de la page d'accueil, une ligne discrète indique `FOXCAT ENERGY · MOTEUR 1.7.719 · DASHBOARD TABLETTE 1.9.3` (ou `MOBILE`). Elle vous permet de vérifier que le moteur et le dashboard sont bien ceux que vous attendez. Si le moteur affiche « indisponible », le capteur « Version moteur FoxCat Energy » ne répond pas : vérifiez l'intégration. Si la version du dashboard est ancienne après une mise à jour, régénérez le dashboard dans le sélecteur « Version du dashboard » (un dashboard déjà installé garde l'ancien affichage).

### Carte « Prévision météo · conseil » (1.9.0)

Sous la frise de l'onglet Planificateur (tablette et mobile), une carte montre la courbe d'ensoleillement sur 36 h, le jour visé, la confiance, un conseil pour le boiler, les machines et le chauffage, et la fiabilité. Son bandeau dit « CONSEIL · NON APPLIQUÉ », ou « REPORT DU BOILER ACTIF » si le report optionnel s'applique. Sans entité météo, elle l'indique et explique où la choisir. Après la mise à jour, **régénérez le dashboard** pour la voir. Aperçus avec données de démonstration : `docs/PREVIEW_CONSEIL_METEO_*.png`.

### Dashboards 1.8.0

La vue **Onduleur** de la tablette affiche la scène animée de l'onduleur, l'oscilloscope triphasé, les relais RRCR et la table des niveaux. Elle lit des capteurs **SolarEdge** propres à l'installation (courants, tensions, puissances) : s'ils n'existent pas chez vous, les valeurs affichent « — ». Le nombre de panneaux du champ PV (22 dans l'installation de développement) est écrit dans le dashboard (`PANELS`).

À l'installation, FoxCat crée `dashboard.yaml` (tablette / PC) et `dashboardmob1.yaml` (mobile) en version **1.8.0**. Un fichier déjà présent n'est jamais remplacé : pour passer à la 1.8.0, choisissez la version dans la liste **Version du dashboard** puis utilisez **Régénérer le dashboard FoxCat** (sauvegarde `.bak`). Sur tablette : onglets Flux (Mina, la pieuvre), Boiler, Machines, Chauffage et **Délestage** dans la barre du bas. Entités propres à votre installation (machines, capteurs de charges) : à adapter dans le YAML. Vues de la 1.7.4 absentes de la 1.8.0 (Logger, Configuration, Coûts, Day-Ahead, Batterie+VE, Contrat) : choisissez la version 1.7.4 pour les retrouver. Retour arrière : sélecteur de version ou `.bak`.

### Choisir et mettre à jour les versions

- Les listes **Version du dashboard tablette/PC** et **Version du dashboard mobile** sont indépendantes.
- Le bouton **Régénérer le dashboard FoxCat** force la régénération, avec une sauvegarde `.bak` avant chaque remplacement.
- La **fusion à trois sources** conserve vos modifications non conflictuelles, signale les conflits et sauvegarde le dashboard courant.
- Si vous modifiez le fichier du dashboard à la main, la liste **Version du dashboard** passe à « Personnalisé » au rafraîchissement suivant, soit 30 secondes au plus.

### Vue « Coûts » à jour

Copiez le YAML de la vue dans l'éditeur de votre dashboard :

- tablette : [`docs/cartes/vue_couts.yaml`](docs/cartes/vue_couts.yaml) ;
- mobile : [`docs/mobile/cartes/vue_couts_mobile.yaml`](docs/mobile/cartes/vue_couts_mobile.yaml).

Elle affiche la tarification active, le comparateur, les coûts réseau, les économies FoxCat et les graphiques de prix. Les entités sont retrouvées par leur nom : rien à remplacer.

Si l'image ne s'affiche pas immédiatement, videz le cache de l'application Home Assistant ou rechargez la page.

---

## 12. Profils de réglages

Sauvegardez vos réglages avant d'expérimenter. Dans **Outils de développement → Actions** :

| Action | Effet |
|---|---|
| `foxcat_energy.save_settings_profile` | Enregistre un profil dans `/config/foxcat_energy/profiles/` (nom de 1 à 64 lettres, chiffres, tirets ou soulignés) |
| `foxcat_energy.load_settings_profile` | Valide puis applique un profil |
| `foxcat_energy.reset_settings` | Restaure les valeurs par défaut du moteur et des machines |

---

## 13. Dépannage

| Symptôme | Cause probable | Solution |
|---|---|---|
| Prélèvement et réinjection inversés | Convention de signe | **Mesures et sources**, inversez la convention |
| Alerte « Sonde de température du boiler indisponible », le boiler ne chauffe plus | La sonde du boiler ne répond plus : FoxCat interdit toute chauffe (même « Forcer la marche ») | Rétablissez la sonde ; la chauffe reprend 60 secondes après son retour. Pour un boiler sans sonde, retirez la sonde de la configuration ou coupez la gestion du boiler |
| La prise du lave-linge se coupe toute seule au démarrage | Démarrage détecté hors heure (garde-fou « prise toujours alimentée ») | Normal : elle se rallume à l'heure creuse ou avec « Démarrage utilisateur » ; sinon relevez « Puissance de début de cycle » si la veille dépasse 10 W, ou décochez l'option |
| Machines allumées alors que le prix est haut, boiler coupé | Mode Backup actif (Internet coupé) | Vérifiez le capteur « Internet en ligne » ; rétablissez la connexion ou coupez l'interrupteur « Mode Backup si Internet coupé » |
| « Météo • Conseil du jour » reste à « Pas de conseil » | Aucune entité météo choisie, entité sans prévision horaire ni quotidienne, prévision de plus de 3 h, ou interrupteur « Conseil météo (consultatif) » coupé | Choisissez l'entité dans **Configurer → Prévisions et IA** ; vérifiez dans Outils de développement que `weather.get_forecasts` répond ; l'attribut `raison` du capteur donne la cause |
| Pas de bilan du soir, ou « Échec » dans « Bilan du soir • Dernier envoi » | Service de notification absent ou mal écrit, application Companion déconnectée, interrupteur coupé | Lisez l'attribut `erreur` du capteur ; vérifiez le nom `notify.mobile_app_…` dans Outils de développement → Actions ; testez avec `foxcat_energy.send_daily_report` |
| Le bilan arrive en texte simple, sans résumé IA | Agent IA non choisi, indisponible ou trop lent (30 s) : repli sur le texte à gabarit | Choisissez l'agent dans **Configurer → Prévisions et IA** ; l'attribut `source` du capteur indique « ia » ou « gabarit » |
| Le bilan arrive sans graphique | Interrupteur « joindre le graphique » coupé, aucune donnée du jour, Pillow absent, ou dossier `config/www` absent au démarrage | Vérifiez l'interrupteur ; redémarrez Home Assistant si `www` vient d'être créé ; le texte part dans tous les cas |
| Le boiler ne démarre pas en heures creuses alors que l'eau est tiède | Le report météo est activé et le soleil est prévu | Regardez l'attribut `report_detail` de « Conseil boiler » ; coupez l'interrupteur de report, ou montez le plancher de température |
| Alerte critique « Boiler en surchauffe » alors que l'eau n'est pas si chaude | Sécurité réglée trop bas (avant la 1.7.709, boost et confort pouvaient la dépasser) | Relevez la sécurité à une valeur supportée par votre chauffe-eau ; boost et confort sont ramenés à « sécurité − 2 °C » |
| Cycle anti-légionelle « Impossible » dans le Planificateur | Contrat sans heures creuses, boiler désactivé ou sécurité à moins de 2 °C de la consigne | Lisez la raison affichée ; relevez la sécurité (au moins 67 °C pour 65 °C) |
| Un prix en €/MWh ou en centimes donnait des valeurs absurdes | Unité non convertie avant la 1.7.709 | Vérifiez que le capteur déclare bien son unité ; un prix qui reste supérieur à 5 €/kWh est ignoré (voir le journal) |
| Flux de prix en `DEGRADE` | Plus de prix reçus et tampon épuisé | Rétablissez Internet ou l'intégration de prix ; le boiler reste en repli confort 45 °C |
| Prix actif à 0 ou « — » | Prix non saisis, capteur indisponible | Vérifiez l'écran **Contrat et réseau** et vos capteurs de prix |
| Coûts trop élevés ou trop faibles | Case « tout compris » mal réglée | Cochez-la si votre prix inclut réseau, taxes et marge ; décochez sinon |
| « Pas encore de données » dans le comparateur | Historique insuffisant | Attendez quelques heures de mesure |
| Comparateur : « kWh sans prix » | Créneaux sans prix connu | Vérifiez la continuité de vos capteurs de prix ; FoxCat n'invente aucun prix |
| Capteur « Comparateur » ou « Coûts réseau » introuvable | Intégration non mise à jour | Mettez à jour, redémarrez, rechargez l'intégration |
| Les graphiques de prix sont vides | Prix dynamique non lu | Vérifiez les entités de **Tarification dynamique** et le capteur **Price Analyzer V2** |
| Boiler : « Commande … non confirmée après 60 s » alors qu'il chauffe | Le capteur de puissance du boiler se rafraîchit lentement ; FoxCat vérifie à 30 s et 60 s | Si la raison dit « Le thermostat a bien reçu l'ordre », attendez : la commande est réévaluée pendant 15 min et repasse à `OK`. Si elle dit « n'est pas passé dans l'état demandé », contrôlez l'entité thermostat du boiler |
| Le boiler ne chauffe pas | Sécurité thermique, mode Manuel, gestion coupée | Contrôlez la température de la résistance, le mode EMS et « Boiler géré par FoxCat » |
| Une machine reste à l'arrêt | Hors fenêtre, ou cycle protégé | Vérifiez la **fenêtre machines** et le statut de la machine |
| Une machine ne se coupe plus ou ne démarre plus toute seule | Gestion automatique désactivée : FoxCat ne commande plus sa prise | Réactivez la gestion automatique de la machine, ou pilotez la prise à la main |
| Le boiler redevient automatique tout seul après « Forcer » | L'eau a atteint la température confort (la marche forcée s'arrête à la consigne), ou la commande forcée a expiré (6 h par défaut) | Pour une eau plus chaude, relevez « Température confort boiler ». Pour la durée, réglez « Durée maximale d'une commande forcée du boiler » (0 = illimitée) |
| Le V2H s'arrête quand je coupe la régulation | Normal : la régulation coupée ou le mode Manuel arrête la décharge | Réactivez la régulation |
| Le délestage oscille | Seuils trop proches | Écartez les seuils de déclenchement et de réarmement, ou allongez les trames de confirmation |
| Les modifications du menu ont disparu | Fenêtre fermée sans enregistrer | Terminez toujours par **« Enregistrer et quitter »** |
| Le dashboard n'apparaît pas | Dashboard non déclaré | Fusionnez `configuration.yaml.snippet` et redémarrez |
| Commandes qui se contrarient | Une ancienne automatisation pilote le même équipement | Désactivez-la |
| Journal : « does not generate unique IDs … periode_tarifaire » ou « Detected blocking call » venant de `foxcat_energy` | Version antérieure à cette correction | Mettez à jour FoxCat et redémarrez Home Assistant ; si les messages persistent, relevez-les (`Paramètres → Système → Journaux`) |

### Aller plus loin

- Le **mode développeur** (Mesures et sources → Avancé) active les diagnostics avancés et les scénarios de simulation, sans effet sur les décisions réelles.
- Les capteurs de l'appareil **Système** donnent l'état du moteur, du métronome et du bus.

---

## 14. Retour arrière

**En cas de doute, dans cet ordre :**

1. Mettez **Régulation FoxCat active = OFF**. Si le boiler ne chauffe plus comme avant, coupez aussi **« Météo : reporter la chauffe réseau du boiler si soleil prévu »**. Pour les machines seulement : coupez l'interrupteur « … pilote les machines » du planificateur dynamique ou bi-horaire, l'ancien planificateur reprend la décision.
2. Appuyez sur **« Libérer l'onduleur à 100 % »**.
3. Passez le **Mode EMS** sur **Manuel**.
4. Si nécessaire, restaurez la version précédente de l'intégration (HACS) et rechargez un profil sauvegardé.
5. Pour le dashboard : restaurez `dashboard.yaml.bak`, ou choisissez la version précédente dans le sélecteur.
6. Pour mainteneur : une release publiée par erreur se retire dans GitHub (Releases → Delete, puis Tags) ; voir [`docs/PUBLIER_UNE_RELEASE.md`](docs/PUBLIER_UNE_RELEASE.md).

> FoxCat n'est pas un dispositif de sécurité certifié : gardez vos protections matérielles (disjoncteurs, thermostats de sécurité) en place.

## Affichage du tableau de bord et appareils ajoutés (1.7.718, dashboards 1.9.2)

- Un appareil mesuré ajouté dans **Configurer → Équipements → Machines** apparaît tout seul dans la carte « Tous vos appareils » de la page Appareils.
- **Configurer → Affichage du tableau de bord** : cases solaire, batterie, véhicule, machines. Elles ne changent que ce qui est affiché ; FoxCat mesure, régule et protège comme avant. Puis « Enregistrer et quitter ».
- Après la mise à jour, régénérez le dashboard pour obtenir la version 1.9.2.

## Notifications (1.7.719, dashboards 1.9.3)

FoxCat tient un journal : changement de prix (ancien et nouveau), mise à jour disponible, alertes de panne.

- **Page « Notifications »** et encadré en haut de l'Accueil tant qu'un message n'est pas lu ; « J'ai lu » le retire.
- **Réglages** sur la page : chaque type se coupe ; « Envoyer sur le téléphone » est désactivé par défaut et utilise le téléphone du bilan du soir (Configurer → Prévisions et IA).
- **Prix** : à partir de 0,01 €/kWh d'écart, au plus une annonce par jour ; rien pour les contrats dynamiques ou Impact.
- **Mise à jour** : seulement si Home Assistant expose une entité de mise à jour FoxCat (installation par HACS).
- Après la mise à jour, régénérez le dashboard pour obtenir la version 1.9.3.
