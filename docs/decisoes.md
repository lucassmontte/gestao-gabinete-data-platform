# Decision log

Each decision has the context, the options considered, what was decided, who decided and what changed because of it. Dates are from November 2026. "The office" is the client, and "the developer" built the new system.

---

## 1. Platform: GCP, with Cloud SQL as the system database

**Context.** The data is personal and sensitive: it belongs to people served by the office. The first version of the system stored it on Supabase. I proposed Google Cloud, for its security controls and the means to implement LGPD, and the client, the stakeholder and the developer all agreed.

Inside GCP, the first idea was to load everything into BigQuery. But the new system writes and changes data all the time: people, requests, official letters.

**Options.**
- BigQuery as the main database: good for analytics, bad for row-by-row writes and has no enforced integrity constraints.
- Cloud SQL PostgreSQL replicated to BigQuery with Datastream: complete, but with an extra fixed cost.
- **Cloud SQL as the only database**, leaving BigQuery out of the current scope.

**Decision.** Cloud SQL PostgreSQL 16 (`db-g1-small`, São Paulo) is the system database. BigQuery was planned at first and ended up not being used: the goal of the project was to run a transactional system. Rules are validated in local DuckDB at no cost.

**Consequence.** The dbt models still carry BigQuery variants of the macros from the first plan. The monthly cost stays at a small database plus storage.

## 2. The website connects straight to the database, with no API in between

**Context.** The website runs on Cloudflare Workers. Its first version used Supabase as the database.

**Decision (with the developer).** Remove Supabase. The back end connects to Cloud SQL through Cloudflare Hyperdrive, with mandatory mTLS and its own login, with no intermediate API to maintain.

**Consequence.** Security now depends on the database: roles, per-table permissions and auditing (see [`seguranca-lgpd.md`](seguranca-lgpd.md)). During the transition, a synchronizer written by the developer copied data between Supabase and GCP. This shaped the load decisions (see [`colaboracao-dev.md`](colaboracao-dev.md)).

## 3. Staging became the official environment

**Context.** There were two projects, staging and production. The client demo ran on staging, and the team started using it.

**Options.** Migrate to the production project (cost and the risk of a second load) or keep staging.

**Decision (mine).** Keep staging as the official environment, with the same name. The production project has no resources; I checked that it generates no cost.

**Consequence.** From then on, no script may recreate the database. Every adjustment is an update on live data, rehearsed first.

## 4. Cleaning rules live in seeds and are decided by the office

**Context.** The legacy system had "- - -" in empty fields, neighborhoods with several spellings, the same community leader written in different ways, mobile numbers missing the leading 9 and invalid tax IDs.

**Decision.** Every rule that needs judgment becomes a seed reviewed by the office, not an `if` hidden in the code:
- neighborhood and community leader mappings;
- reviewed duplicate pairs;
- tag rules.

Objective rules live in the models:
- "- - -" becomes null;
- 8-digit mobile numbers get the 9;
- invalid phone numbers are discarded;
- impossible birth dates are discarded;
- coordinates outside the region are discarded.

**Consequence.** Running again gives the same result, and a reviewed decision never comes back for review. The exceptions spreadsheet only shows what is still pending.

## 5. Duplicates: automatic rules and manual review

**Context.** 112 people were registered more than once in the legacy system.

**Decision.** Three rules generate candidates:
- A: same tax ID;
- B: same full name, with no conflicting data;
- C: same phone and birth date, with a similar name.

Every pair is reviewed, and the manual decision overrides the rule. Merging keeps the phone numbers and all service entries of the merged records. An invalid tax ID is not deleted: it goes to a pending field with the reason.

**Consequence.** 3,366 records became 3,249 people, with no data lost.

## 6. Service entries: free text is split by dates

**Context.** In the legacy system, the service history was a free text field: "UROLOGIST APPOINTMENT ON 04/02/26. CT SCAN 28/12/26 ..." (translated example).

**Decision (with the office).** Each date marks one service entry, and the text before it belongs to it. Tags (exam, appointment, social action...) come from rules validated one by one. Service entries live in a schema separate from the people records.

## 7. Dates: opening = record creation; due date only in the future

**Context.** "Impossible" dates appeared: in the future (they were appointments) and in 2006 or 1026 (typos for 2026).

**Options evaluated and rejected.**
- Use only month and year.
- Always use the date in the text as the due date. That would leave 2,061 entries due before they were opened.

**Decision (the office's, after my analysis).**
- Opening date = date the record was created.
- Due date = date in the text, only when it is after creation.
- A year outside 2025–2026 is treated as 2026, and the original text is kept.

**Consequence.** The entry code is still computed from the original date, so ids already in the cloud do not change.

## 8. Group close dates and use the action as the group

**Context.** A single service showed up as four, for example exams on March 23, 24, 25 and 26. And one social action (toys and food baskets) generated three tags.

**Decision (the office's, from two real examples).**
- Dates within **30 days** of the group's first date become one entry, and each service becomes a tag with its own date. I compared windows of 7, 15, 30, 45 and 60 days before the choice.
- The action (social action, neighborhood event...) becomes the group, and the tags are the details.
- Redundant tags were removed: "hospital care" when the hospital was only the exam location, and "therapy" inside "physiotherapy".

**Consequence.** 3,634 entries became 3,473. A grouped entry keeps the id of its oldest part, so 3,473 ids did not change.

## 9. A new rule does not change what was already validated

**Context.** New rules created for the 33 entries left without a tag were also changing entries already checked.

**Decision (the office's).** New rules apply **only** to untagged entries. I confirmed that tag rows went from 5,194 to 5,227, exactly the 33 cases.

## 10. No new columns in system tables; fix values in the ones the screen uses

**Context.** To store the due date and the action, I created new columns in the service entries table. But the requests screen reads other tables, filled by the developer from those entries, which already had columns for opening, due date, category and tags.

**Decision (the office's).** No new structure. The columns were removed, and the fix was applied only to the values the website already reads:
- the due date, computed by the database as opening + term, was fixed through the term;
- the category followed the developer's rule, which I reproduced and matched on 100% of requests before using it;
- merged requests went to the system's **trash**, not deleted.

**Consequence.** The website showed the fix with no change to the developer's code.

## 11. No service account keys

**Context.** The GCP organization blocks service account keys, including HMAC. The developer's plan relied on one key for sign-in and another for files.

**Decision (mine).**
- Sign-in uses Identity Platform: the back end validates the token with public keys, and account approval is stored in a table.
- Files go through a Cloud Run service that signs URLs with its own identity (signBlob), with no key file.

A policy exception stayed as plan B, only if the developer needed it.

## 12. LGPD and governance owned by the data area

**Decision (mine).** LGPD governance belongs to the data area (auditor role), not to the developer. The measures are in [`seguranca-lgpd.md`](seguranca-lgpd.md).

## 13. Website changes requested from the data and the meetings

**Context.** System usage and client meetings showed what was missing on the website.

**Decision (mine).** I asked the developer for, among other changes:
- an account profile only for official letters;
- a support level for people who belong to the elected official's team;
- a customizable, printable registration form;
- a way for managers to correct the dates of entries brought from the legacy system.

Each request came back as an SQL package with instructions, which I reviewed and applied to the database (flow in [`colaboracao-dev.md`](colaboracao-dev.md)).

## 14. Show the client where the errors come from

**Context.** The client did not believe there was so much wrong and missing data.

**Decision.** I built two reports:
- a **minimum registration** report, read from the new database, with invalid tax IDs highlighted;
- an **analysis of the original spreadsheets**, inside the spreadsheet the client already knows, with a summary tab in front and the data untouched.

**Consequence.** Both reports reach the same number: 507 complete records. This showed the missing data came from the legacy system, not from the migration.
