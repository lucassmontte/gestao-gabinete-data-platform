# Working with the developer

The new system (website and back end) belongs to the partner developer. The database, migration, security and LGPD were mine: I designed and built the database structure (schemas and tables) and loaded the cleaned legacy data into it first, and the website started from that data. The developer then sent the SQL adjustments his screens needed inside it. Since we both touched the same database, we agreed on rules so neither would break the other's work. His code is not in this repository.

**Where changes came from.** Website changes started as my requests, based on what I saw in the data and what the client asked in meetings. Examples: the official letters assistant profile, the new support level, the customizable registration form and the date fixes for entries brought from the legacy system. The developer implemented them on the website and sent back the package of database changes, which I reviewed and applied.

## Responsibilities

| Area | Owner |
|---|---|
| What changes on the website (requests from data and client meetings) | I request |
| Website implementation, screen rules, per-module permissions, transition synchronizer | Developer |
| Legacy structure, load, cleaning, tags, dates | Me |
| Database structure and first data load | Me |
| Adjustments the website needs in the database | Developer sends the SQL adjustment; I review, rehearse and apply |
| Environment security, secrets, backup, LGPD | Me, with governance in the data area |

## Legacy load contract

Once the website had tables pointing to legacy data, we agreed on these rules for every load:

1. **Upsert only, by stable key**, with `is distinct from`, so nothing is rewritten without a change (that caused false version conflicts on screen).
2. **Never** `truncate`, never delete and reinsert, never delete just because a record left the source. Cleanup only on legacy rows the system does not use; foreign keys reject the rest.
3. **Do not touch** rows created by the system (`cd_origem = 'sistema'`) or consent columns.
4. **Skip** anyone deleted under LGPD or by the system.
5. Every load transaction sets the author to `carga.legado` and takes an **advisory lock**, the same one used by LGPD erasure.

All my update scripts follow this contract and end with checks. If any number diverges, the whole transaction is rolled back.

## The developer's SQL adjustments

Each adjustment arrives as a package: an SQL file and a readme explaining what it does, how to check it, how to undo it and the file's **SHA-256**. My flow for each one:

1. Read the readme and the whole SQL: what changes, what doesn't, locks, data impact.
2. Check the **SHA-256** against the readme, to be sure it is the file he tested.
3. **Rehearse**: run the whole file in one transaction with a rollback at the end, checking the success message the package prints.
4. Apply outside office hours and verify with the website's login.
5. Keep the file and the undo package.

Packages applied this way include:
- changes inside the existing schemas and tables so the website screens work;
- replacing the website login with one without owner powers;
- the registration form template table;
- a new account profile and a new support level, after a client meeting.

## Decisions we made together

- **No service account keys.** The organization blocks them. I proposed sign-in validated with public keys and the signed URL service on Cloud Run. The developer adapted the website.
- **Removed entries and the synchronizer.** Before merging entries, I read the synchronizer's code to confirm that a record removed in GCP **does not come back**: it stays in the app flagged for review. I sent the developer the list of 161 merged entries (codes only, no personal data).
- **The screen reads requests, not entries.** The website showed the old data because the requests screen uses a copy the developer made. Instead of asking for code changes, I fixed the values in the columns the screen already uses, following the title, category and term rules from his load. The category rule reproduced 100% of requests before I used it.
- **Trash instead of delete.** Merged requests went to the system's trash (soft delete, recoverable), as he had set up for legacy data.

## How we communicated

- Each round of changes became a **document for the developer**, starting with "what you need to decide now" and "what you need to do", followed by what changed, with numbers and examples.
- When I made a mistake (an unnecessary column, for example), the document said so and listed what was undone.
