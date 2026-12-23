# The system in use

The migration was the first part. Today the website is **used by the office team** and writes directly to the GCP database built in this stage: it registers people, opens and tracks requests, records official letters and appointments, attaches files and exports reports.

Snapshot from December 2026. Totals only, taken from the database with read queries.

## What the team creates on the website

| Type | From the migration | Created on the website later |
|---|---|---|
| People | 3,249 | 43 |
| Requests | 3,473 | 25 |
| Community leaders | 42 | 37 |

## Recorded activity

- About **1,150 changes** made by the team were recorded in the audit history in the last month, each with who and when.
- Most common actions in the system's event log: adding and editing people, editing request tags, exporting reports, adding leaders and requests, editing letters and the calendar, uploading files.
- Automated routines also show up: the bucket-to-database consistency check and the scheduled trash cleanup.

## The structure behind it

- **Database:** 14 schemas and about 54 tables. From the legacy system: registry, service entries and reference data. From the new system: access, team, requests, letters, calendar, communication, files, configuration and system. Plus auditing and LGPD.
- **Accounts:** administrator and attendant profiles, and an official letters assistant profile created after a client meeting. Each team member has their own account, approved by the administrator.
- **Writes:** all go through the website login, which only has the system role's permissions, and are recorded in the audit history.

## What this changes for the data work

With the website writing directly, the database is no longer a copy of the migration; it is the source of truth. So:

- no script recreates the database. Every adjustment is an update, rehearsed and checked before writing;
- legacy updates only touch legacy rows, never what the team created;
- quality reports (minimum registration, for example) read the live database, so they include the team's fixes.
