# Data platform for a political office management system

Migration of a legacy system's database to Google Cloud, with data cleaning and standardization in dbt. It also covers database security and LGPD (Brazil's data protection law), the staging environment and the joint work with the developer of the new system.

The system is **in production**: the office team registers people, opens requests and records official letters on the website, and everything is written directly to the database built in this stage.

> **This is an anonymized portfolio repository.** It contains no real data. People's names, the client, GCP projects, addresses and e-mails were replaced with examples, and seeds holding decisions about real people were replaced with fictitious rows. The partner developer's code is not here; our collaboration is described in [`docs/colaboracao-dev.md`](docs/colaboracao-dev.md). Code comments, table names and column names are in Portuguese.

## My role

I was responsible for **data engineering, security and staging**:

- proposed Google Cloud for the sensitive data, adopted by the client and the developer;
- designed and built the migration pipeline (extraction, dbt, load);
- made the cleaning decisions with the office (duplicates, dates, tags) and recorded each one;
- built the GCP database with security and LGPD from day one (roles, auditing, masking, tested backups);
- reviewed, rehearsed and applied the SQL packages sent by the developer;
- delivered data quality reports to the client.

## Architecture

```mermaid
flowchart LR
    A[Legacy system spreadsheets<br/>25 .xlsx files] --> B[Python extraction<br/>landing CSV]
    B --> C[dbt<br/>staging → intermediate → marts]
    C -->|local validation, no cost| D[(DuckDB)]
    C -->|load and updates| E[(Cloud SQL PostgreSQL 16<br/>southamerica-east1)]
    F[Cloud Run<br/>signed file URLs] --- G[(Cloud Storage<br/>attachments)]
    H[Website and back end<br/>Cloudflare Workers] -->|Hyperdrive + mTLS| E
    H --> F
    I[Identity Platform<br/>team sign-in] --> H
```

| Layer | Choice | Why |
|---|---|---|
| Transformation | dbt (staging → intermediate → marts) | Versioned and tested cleaning rules; the office's decisions live in seeds |
| Validation | Local DuckDB | Test the rules at no cost before going to the cloud |
| System database | Cloud SQL PostgreSQL 16 (`db-g1-small`) | The system is transactional; Postgres serves the app and supports pgAudit |
| Files | Cloud Storage + Cloud Run service | Signed URLs without service account keys (the organization forbids keys) |
| Sign-in | Identity Platform | Password recovery and team accounts, no passwords stored in the database |

## Project numbers

| | |
|---|---|
| Records in the legacy system | 3,366 |
| People after merging duplicates | 3,249 (112 people were registered more than once) |
| Records with all required fields in the legacy system | 507 (15%) |
| Tax IDs (CPF) filled in but invalid | 252 |
| Service entries found in free text | 3,634 → 3,473 after grouping close dates |
| Tag rules validated with the office | 93 |
| Database today | 14 schemas, about 54 tables |
| Created by the team on the website after the migration | 43 people, 25 requests, 37 community leaders |

## Documentation

| Document | Content |
|---|---|
| [`docs/decisoes.md`](docs/decisoes.md) | **Decision log**: context, options, decision and consequence |
| [`docs/seguranca-lgpd.md`](docs/seguranca-lgpd.md) | Environment security and LGPD in the database |
| [`docs/colaboracao-dev.md`](docs/colaboracao-dev.md) | How I worked with the developer: load contract, SQL packages, rehearsals |
| [`docs/estado-atual.md`](docs/estado-atual.md) | The system in use: the website writing directly to GCP |
| [`docs/licoes.md`](docs/licoes.md) | What went wrong and what I learned |

## Structure

```
dbt_gabinete/        dbt models, portable macros (DuckDB, with BigQuery variants not used in production), tests and rule seeds
pipeline/            migration and GCP update scripts (the update scripts have a dry-run mode)
pipeline/sql/        database structure, LGPD and permissions
servicos/arquivos/   Flask service on Cloud Run that signs upload and download URLs
docs/                decisions, security, collaboration and current state
```

## Running locally

The pipeline needs the legacy system extract, which is not in this repository.

```bash
python -m venv .venv && .venv/Scripts/pip install dbt-duckdb pandas openpyxl
.venv/Scripts/python pipeline/rodar_tudo.py   # extracts, runs dbt seed + build + tests and creates the reports
```

The scripts that write to GCP (`pipeline/07`, `10`, `11`, `13`) run as a **dry run** by default: they do everything inside one transaction and roll it back at the end. They only write with `--aplicar`.
