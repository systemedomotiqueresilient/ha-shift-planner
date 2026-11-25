# CLAUDE.md — ha-shift-planner

Intégration Home Assistant du projet Système Domotique Résilient (SDR).

## Principe
- Le **calendrier cible** (ex. Calendrier local) est la seule source de vérité. L'intégration ne stocke que les modèles (options de l'entrée).
- Chaque événement écrit porte dans sa description le tag
  `[shift_planner:<entry_id>:<model_id>:<AAAA-MM-JJ>]`. C'est lui qui permet de relire, remplacer et effacer
  *uniquement* les événements du planning, sans toucher au reste du calendrier.
- Modèle `day` → `day_type` parmi rest/leave/sick/holiday/other ; modèle `work` → `work` ; jour vide → `none`.
- Jours fériés = **surcouche en lecture** (`holiday_calendar`), jamais écrits. Affectation explicite > férié > rien.
- Un jour = un modèle au plus. Appliquer un modèle remplace ce qui y était.
- Pause « plage fixe » = deux événements → l'état `on/off` du calendrier et le `binary_sensor` Au travail reflètent la vraie présence.

## Fichiers
- `model.py` : logique pure (segments, pause, validation, payloads d'événements). Pas d'objet HA.
- `calendar_io.py` : lecture/écriture du calendrier cible via l'entité (`DATA_COMPONENT`).
- `coordinator.py` : relit J-1 → J+14 chaque minute, calcule les segments de travail.
- `services.py`, `websocket.py` : écriture (sous verrou par planning) + API de la carte.
- `report.py` : relevé mensuel (pur, testé), `pdf.py` : mini-générateur PDF sans dépendance, `export.py` : rendu PDF/CSV, export fichiers, vue HTTP de téléchargement.
- `reminders.py` : rappels (logique pure) ; `notifications.py` : planification, anti-répétition (Store), alertes admin, envoi (`async_send`, à brancher sur `admin_phone.async_notify_admin`).
- `frontend/shift-planner-card.js` : carte sans build ni dépendance, servie par l'intégration.

## Code commun SDR (ha-sdr)
- `admin_phone.py` : copie EXACTE de ha-sdr (1.3.0, SHA-256 38f74609…8ddf8), jamais modifiée ici ; vérifiée par `tests/test_sdr.py`. Ne pas la reformater (ruff format l'accepte tel quel).
- `check_manifest.py` (racine) : vérificateur du manifest commun, copié de ha-sdr, appelé par les tests.
- Toute évolution se fait dans ha-sdr, puis on recopie et on met à jour le SHA-256 du test.

## Standards
- Fichier `VERSION` = `manifest.json` = `const.VERSION` = `CARD_VERSION` (JS) = CHANGELOG.
- `ruff check` et `ruff format` propres ; `pytest` avec couverture ≥ 50 % (actuellement ~96 %).
- Textes FR/EN : `strings.json` = `translations/en.json`, plus `translations/fr.json`.
- Aucune dépendance Python ajoutée (`ical` n'est utilisé que par les tests via Calendrier local).
- Commits signés « systemedomotiqueresilient » avec l'adresse noreply GitHub.

## Tests
```
pip install -r requirements_test.txt
pytest --cov=custom_components.shift_planner
ruff check . && ruff format --check .
cd tests/frontend && npm install && npm test   # carte (jsdom)
```
