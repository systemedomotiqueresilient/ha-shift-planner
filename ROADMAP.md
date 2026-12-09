# Roadmap

Pistes à venir, **sans objectif de version** : l'ordre indique la priorité du moment, pas un calendrier.

## Saisie
- [ ] Sélection de plusieurs jours par glissé sur la carte.
- [ ] Éditeur visuel de la carte (choix du planning, premier jour de la semaine).
- [ ] Note libre par jour (rendez-vous, remarque).
- [ ] Heures supplémentaires par jour.
- [ ] Demi-journées : deux modèles le même jour (ex. RTT le matin + poste l'après-midi). Pas de besoin immédiat.
- [ ] Import d'un export Roster-Calendar Pro ou d'un fichier ICS existant (reprise de l'historique).

## Plusieurs personnes : vue commune « Famille » / « Service »
- [ ] À la création d'un planning, proposer « Créer un calendrier pour ce planning » : un vrai Calendrier local vide, créé par Shift Planner (ou garder un calendrier existant).
- [ ] Nouveau type d'entrée « Vue commune » : choix des plannings réunis.
- [ ] Calendrier commun en lecture seule, calculé à la volée depuis les calendriers de chaque personne (rien n'est recopié) : événements « <Personne> · <Poste> », personne et type de journée dans la description. Utilisable par le déclencheur calendrier, `calendar.get_events` et les blueprints.
- [ ] Capteurs de synthèse : personnes au travail maintenant (nombre + liste), tous les occupants au travail, la même chose pour demain ; pour un service : qui est de poste, qui est en congé cette semaine.
- [ ] Blueprints livrés avec l'intégration (ex. chauffage selon les présences au travail, annonce des horaires du lendemain).
- [ ] Rappels sur la vue commune (ex. « demain, personne à la maison avant 18 h »).
- [ ] **Fenêtres d'absence pour les tâches lourdes** : capteurs « Logement vide d'après le planning » (on/off) et « Prochaine fenêtre d'absence » (début, fin, durée), déclencheur/événement au début d'une fenêtre d'une durée minimale réglable, avec contrôle de la présence réelle (entités person) en garde-fou (jour de maladie non saisi, visite…).
- [ ] **Tâches d'absence en sous-entrées de configuration** (fonction facultative, rien ne tourne tant qu'aucune n'est ajoutée) : bouton « + Ajouter une tâche d'absence » sous le planning ; chaque tâche = action à lancer (sauvegarde `backup.create_automatic` proposée en premier, ou un script), durée minimale d'absence, garde-fou par les entités person.
- [ ] En option pour les utilisateurs avancés : blueprint « Lancer une tâche pendant une absence », importable depuis le README : par exemple `backup.create_automatic` (sauvegarde et envoi vers le cloud) quand tout le monde est au travail, plutôt qu'à l'heure « optimale » de HA, qui ignore l'occupation et peut saturer la connexion pendant qu'un occupant regarde la TV par internet. Fonctionne aussi pour un seul occupant (son propre planning).
- [ ] Carte « vue d'équipe » : une ligne par personne.
- [ ] Documentation : la vue commune réunit les horaires de plusieurs personnes (collègues pour un service) ; tout reste local.

## Internationalisation et rosters
- [ ] Modèles de départ adaptés à la langue et aux usages (ex. Early / Late / Night pour les rosters anglo-saxons).
- [ ] Cycles prêts à l'emploi (2-2-3, 4 on / 4 off, 8 jours / 6 jours, 5x8…) proposés dans le mode Cycle.
- [ ] Autres langues que FR/EN.

## Télétravail : travailler sans quitter le logement
Constat du 2026-12-08 : rien n'est prévu aujourd'hui. Un modèle de travail est compté comme travail (heures, relevé, « Au travail » allumé), mais les fonctions prévues (fenêtres d'absence, trajet, tâches d'absence) supposent qu'un poste éloigne la personne du logement.
- [ ] **Lieu du poste** sur chaque modèle de travail : « sur site » (par défaut) ou « télétravail (domicile) ». Exemple : un modèle « Télétravail 09:00 – 17:00 ».
- [ ] Le télétravail reste du **temps de travail** : heures effectives, relevé PDF/CSV (avec un total « dont télétravail »), capteur « Au travail » allumé, type de journée `work`, rappels de la veille.
- [ ] Mais la personne est **présente au domicile** : capteur « Absent du logement (planning) » éteint, aucun trajet, jamais de fenêtre d'absence ni de tâche d'absence (sauvegarde, etc.) sur ces heures. Les tâches lourdes qui saturent la connexion sont même à éviter pendant le télétravail (visioconférences).
- [ ] Nouvel attribut ou capteur « Lieu de travail aujourd'hui » (`site` / `home`), pour les automatisations (chauffage du bureau, ne pas déranger pendant les heures de télétravail, éclairage).
- [ ] Journée mixte (télétravail le matin, site l'après-midi) : à relier aux demi-journées (deux modèles le même jour).

## Calendrier cible distant (NAS, CalDAV)
Constat du 2026-12-06 (code de HA 2026.2.3) : Shift Ledger a besoin d'un calendrier qui sait **créer ET supprimer** des événements (remplacer ou effacer un jour). Dans HA, seuls Calendrier local, Google Agenda (cloud) et Rachio le font. **CalDAV ne sait que créer** : un calendrier Synology Calendar, Nextcloud ou Radicale relié par CalDAV n'est donc pas encore utilisable comme cible. L'intégration **Synology DSM** n'a pas de calendrier (capteurs, caméras, sauvegarde, mises à jour… seulement) : elle ne peut pas l'exposer d'elle-même.
- [ ] Suivre la demande « suppression et modification d'événements » pour le calendrier de HA et CalDAV (discussions home-assistant/discussions #3773). Piste à décider par Mathieu : proposer nous-mêmes la suppression d'événements dans l'intégration CalDAV du cœur (amélioration d'une intégration existante, voie native). Pas de client CalDAV maison dans Shift Ledger (dépendance Python en plus, doublon du cœur, règle « pas de bricolage »).
- [ ] Dès qu'une intégration CalDAV de HA sait supprimer : accepter le calendrier distant comme cible, sans autre changement (le test « créer + supprimer » de la configuration le détectera seul).
- [ ] Guide de mise en œuvre « Héberger le planning sur le NAS » (Synology Calendar d'abord) : installer le paquet Calendar sur le NAS, créer un calendrier dédié, relever son adresse CalDAV, l'ajouter dans HA avec l'intégration CalDAV (compte dédié, HTTPS), puis le choisir comme calendrier cible. Adresses exactes et écrans à vérifier sur un vrai NAS.
- [ ] Si l'intégration Synology DSM est installée, le proposer à la création du planning (simple information avec lien vers le guide, rien d'automatique).
- [ ] Calendrier distant injoignable (NAS éteint, réseau) : lecture en INFO avec UpdateFailedUnreachable (pas de faux rapport Bug Beacon), écritures refusées proprement avec alerte admin, capteurs gardant la dernière valeur connue.
- [ ] En attendant : le planning reste dans Calendrier local, et le NAS peut déjà en garder une copie par les sauvegardes de HA (stockage réseau). Piste à étudier : export ICS du planning vers un dossier du NAS (même mécanisme que le relevé), pour l'afficher dans Synology Calendar en lecture.

## Lieu de travail et trajet
- [ ] Lieu de travail facultatif, par planning et, si besoin, par modèle (missions d'intérim qui changent de site), au choix de l'utilisateur :
  - **en durée** : temps de trajet aller et retour saisi à la main (ex. 25 min) ;
  - **par l'adresse** : une zone de Home Assistant pour le lieu de travail, et le temps de trajet lu dans un capteur existant choisi par l'utilisateur (Waze Travel Time, Google Travel Time, HERE…). Shift Ledger n'appelle lui-même aucun service en ligne (local-first) ; sans capteur, repli sur la durée saisie.
- [ ] Capteur « Absent du logement (planning) » : du début du poste moins le trajet aller jusqu'à la fin du poste plus le trajet retour (pause fixe : absent si la pause est plus courte qu'un aller-retour). Les fenêtres d'absence (vue commune, tâches d'absence) l'utilisent à la place des seules heures de poste.
- [ ] Capteurs « Heure de départ » et « Retour prévu à la maison » ; rappel de la veille avec l'heure de départ (« Demain : Nuit 21:30, départ 21:05 »).
- [ ] Avec une zone : la présence réelle (entité person dans la zone du travail) confirme ou corrige l'estimation.
- [ ] **Fiabilité différente à l'aller et au retour** : le départ avant le poste est une donnée sûre (la personne doit être au travail à l'heure) ; le retour après le poste n'est qu'une **estimation au plus tôt** (courses, détour, rendez-vous). Après la fin du poste, ne jamais conclure « rentré » ou « présent » d'après le planning : « Retour prévu » vaut « pas avant », la personne reste considérée absente jusqu'à ce que la présence réelle (entité person) la voie revenir, et les automatisations de retour (chauffage, éclairage) se déclenchent sur la présence réelle, le planning servant seulement à anticiper (préchauffage).

## Compteur de RTT (et autres congés)
- [ ] Compteur de RTT par planning : acquis, pris, planifiés (posés à venir), restants à date et en fin de période.
- [ ] Acquisition réglable : quantité par période (ex. +1 par mois, +0,5 par quinzaine) ou forfait annuel, date d'acquisition (début ou fin de période), plafond éventuel.
- [ ] Période de décompte au choix : année civile (1er janvier – 31 décembre), période de référence des congés payés (1er juin – 31 mai), ou date de départ personnalisée (contrat, mission) ; à la fin de la période : report du solde ou remise à zéro.
- [ ] Solde de départ (reprise d'un compteur existant) et ajustements manuels datés.
- [ ] **Demi-RTT** en acquisition comme en décompte (pas de 0,5) : modèle « ½ RTT » qui décompte 0,5 ; à relier aux demi-journées (deux modèles le même jour, voir « Saisie »).
- [ ] Modèle « RTT » présent par défaut (journée entière, type Congé), relié au compteur ; proposé aussi aux installations existantes qui ne l'ont pas.
- [ ] Capteurs : RTT restants (à date), RTT restants en fin de période, RTT planifiés ; section dans le relevé PDF/CSV.
- [ ] Rappel facultatif quand des RTT risquent d'être perdus en fin de période.
- [ ] Même mécanisme ouvert aux autres compteurs (CA, récupération), plus tard.

## Suivi
- [ ] Plage de nuit configurable (21 h – 6 h par défaut ; certaines conventions : 22 h – 7 h).
- [ ] Base hebdomadaire configurable (35 h par défaut ; temps partiel, forfaits).
- [ ] Taux de majoration et contingent d'heures supplémentaires dans le relevé.
- [ ] Saisie des heures payées du bulletin pour afficher l'écart dans le relevé.
- [ ] Relevé hebdomadaire (pour les agences qui paient à la semaine).
- [ ] Totaux hebdomadaires en plus du total mensuel.
- [ ] Rafraîchissement sur changement d'état du calendrier cible plutôt que toutes les minutes.

## Fiabilité
- [ ] Action de notification de test (consigne du référent, essais sur Apple Watch) : envoie un rappel d'exemple même si aucun rappel n'est dû aujourd'hui.
- [ ] Essais en conditions réelles de la carte (app compagnon iPhone, navigateur bureau).
- [ ] Vérification des changements d'heure (mars / octobre) sur un poste de nuit.

## Diffusion
- [ ] Publication GitHub puis demande d'ajout aux dépôts par défaut de HACS.
- [ ] Fiche Substack SDR.
- [ ] Informer le projet HACS **HomeShift** (Gamso/homeshift, modes de journée pilotés par calendrier) : Shift Planner peut lui servir de calendrier source.

## Fait
- [x] Modèles avec pause en durée ou en plage fixe (0.1.0).
- [x] Type de journée : repos, congé (CA/RTT), maladie, férié (0.2.0).
- [x] Jours fériés en surcouche, déclarables travaillés (0.3.0).
- [x] Mode Cycle dans la carte : motif + période, avec confirmation (0.4.0).
- [x] Relevé d'heures mensuel PDF/CSV, export dans un dossier, envoi par mail via automatisation (0.5.0).
- [x] Cycle calé sur le lundi (0.6.0).
- [x] Rappels de veille et compte à rebours avant congé, alertes administrateur, admin_phone 1.3.0, manifest commun SDR (0.7.0).

## Écarté pour l'instant
- Synchronisation avec un service tiers (contraire au principe local-first).
