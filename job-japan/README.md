# job-japan

Veille automatisée d'offres **SysAdmin Linux / DevOps / SRE / Cloud** au Japon, **étranger-friendly** et **sans niveau de japonais requis**, avec extraction de l'information **aide au visa** et scoring IA (Gemini).

## Sources intégrées

- **TokyoDev** (`tokyodev.com`) : offres anglophones avec badges explicites (`No Japanese required`, `Apply from abroad` vs `Japan residents only`) et JSON-LD `JobPosting`.
- **Japan Dev** (`japan-dev.com`) : données structurées Nuxt/Algolia + sitemap XML avec champs `japanese_level_enum`, `candidate_location` et `sponsors_visas`.
- **Relocate.me** (`relocate.me`) : offres au Japon incluant systématiquement relocation et sponsoring visa.
- **LinkedIn** (`linkedin.com/jobs-guest`) : requêtes ciblées DevOps/SysAdmin/SRE au Japon (mode résilient : s'arrête proprement en cas de HTTP 429/999 sans bloquer les autres sources).

> **Note concernant GaijinPot Jobs** : `jobs.gaijinpot.com` bloque les requêtes HTTP automatisées via Akamai Bot Manager (`HTTP 403`), il n'est donc pas activé par défaut.

## Installation locale

```bash
cd job-japan
python3 -m venv venv
./venv/bin/pip install -r requirements.txt
```

## Utilisation

```bash
cd job-japan

# Aperçu sans écriture en base ni envoi d'email
./venv/bin/python main.py --dry-run

# Exécution ciblée sur certaines sources + export HTML local
./venv/bin/python main.py --dry-run --no-ai --sources tokyodev,japandev,relocateme --export-html preview.html

# Filtrer strictement les offres avec visa sponsorisé depuis l'étranger
./venv/bin/python main.py --overseas-only

# Exécution complète (persistance SQLite + Gemini + email SMTP)
./venv/bin/python main.py
```

## GitHub Actions

Le workflow [.github/workflows/scraper_japan.yml](../.github/workflows/scraper_japan.yml) tourne 2 fois par jour en parallèle de `scraper_vie.yml` avec un artifact SQLite séparé (`jobs_japan_db`) et réutilise les mêmes GitHub Secrets (`GEMINI_API_KEY`, `EMAIL_FROM`, `EMAIL_TO`, `EMAIL_PASSWORD`, `SMTP_SERVER`, `SMTP_PORT`).

## Variables d'environnement / GitHub Secrets

- `GEMINI_API_KEY` : clé API Gemini (optionnelle — fallback heuristique automatique sinon)
- `EMAIL_FROM`, `EMAIL_TO`, `EMAIL_PASSWORD` : identifiants SMTP (ex: Gmail App Password)
- `SMTP_SERVER` (défaut : `smtp.gmail.com`), `SMTP_PORT` (défaut : `587`)
- `OVERSEAS_ONLY` (`true`/`false`, défaut `false`) : ne garder que les offres `overseas_ok`
- `ALLOW_BASIC_JAPANESE` (`true`/`false`, défaut `false`) : autoriser le japonais conversationnel/basique
- `ENABLED_SOURCES` (défaut : `tokyodev,japandev,relocateme,linkedin`)

## Tests

```bash
./venv/bin/pytest -v
```
