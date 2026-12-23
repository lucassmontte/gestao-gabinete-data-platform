# Security and LGPD

The database holds tax IDs (CPF), health data (in service entries) and level of political support. The last two are sensitive data under LGPD (Brazil's data protection law). So security was built together with the migration, not after it.

The SQL in this repository is the base layer. Some controls described here, such as omitting free text from the history, were added by SQL packages from the partner developer that I reviewed and applied; those files are not in this repository.

## Database access

| Measure | How |
|---|---|
| Network | No unauthenticated access: connections require mTLS or go through the Cloud SQL Connector (TLS + IAM) |
| Website login | A login created with SQL, outside the superuser group, holding only the system role and with session limits (idle transaction, lock and statement timeouts). The old login, created in the console, had owner powers and was replaced |
| Roles | `papel_sistema` (website), `papel_relatorio` (masked reads) and `papel_auditor` (history and LGPD). Permissions granted table by table |
| The website cannot | TRUNCATE tables, create triggers or read the audit history directly |
| People | Personal Google sign-in (IAM), no shared passwords |
| Secrets | All in Secret Manager. The developer can read only the app's secrets, never the administrator's. No key files |

## Team sign-in (Identity Platform)

- E-mail and password, at least 10 characters with upper case, lower case and a number.
- **Email enumeration protection.**
- Each person creates their own access, with no passwords imported from the legacy system, and the administrator approves it.
- No second factor (MFA), by client decision.
- The website validates the token with Google's public keys, without a service account key.

## Files

Files are stored in a bucket with **no public access**, uniform access, no versioning and a 7-day soft delete. The Cloud Run service:
- requires a website token on every route except the health check;
- only accepts paths in a fixed format (type/owner/file) and limits size;
- signs upload URLs that cannot overwrite an existing file;
- signs download URLs valid for 5 minutes by default (15 at most).

## Auditing and backup

- **Change history** through triggers on every business table. The back end identifies the attendant (`app.usuario`). The legacy load writes as `carga.legado`, and the developer's packages write with the package name.
- **pgAudit** enabled (read, write, DDL and roles), **without logging parameters**, so tax IDs and health text do not end up in logs.
- **Free text** (service reports, notes, descriptions) appears in the history only as "[omitted]". It records that it changed, who changed it and when, but not the content, because short health text can be guessed even from a hash.
- **Daily backups** with 7-day retention and point-in-time recovery (PITR). **Restore was tested** by creating a clone, deleted afterwards.

## LGPD in the database

| Right or obligation | Implementation |
|---|---|
| Data subject access | Function that exports everything about a person (record, service entries, tags) |
| Erasure | Function that deletes the person and linked records. It only runs with prior authorization recorded by the auditor, and logs the deletion so the next load does not bring the person back |
| Legal basis | Legal basis and consent fields. Legacy data entered as "not informed", to be completed in the system |
| Sensitive data | Health tags flagged as sensitive: users who are not managers or authors see the entry without its content |
| Reports | Masked views for the reporting role |
| Actual erasure time | Documented: it is only complete when backups and PITR still holding the person expire |

## Points raised with the data protection officer

- The legal basis for contacts that came from the legacy system.
- Level of political support as sensitive data, including the level for the elected official's team.
- The bucket's 7-day soft delete within the erasure procedure.
