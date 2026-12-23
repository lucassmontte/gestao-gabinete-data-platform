# What went wrong and what I learned

## Wrong permission diagnosis

Creating an HMAC key kept failing, and I assumed it was propagation delay for the new account. Only after reading the audit log entry in JSON did I see it was the same organization policy that blocks service account keys. **Lesson:** read the audit log message before retrying.

## A certificate error that looked like an attack

The database connection started failing with `CERTIFICATE_VERIFY_FAILED`, and the first suspicion was software intercepting the connection. The check showed Google's certificate was genuine and the antivirus had found nothing. The cause was an environment variable created by the PostgreSQL installer (`CURL_CA_BUNDLE`), which replaced the certificate list used by Python. **Lesson:** check TLS environment variables; the scripts now remove this variable for their own process only.

## A new column that was not needed

To store the due date and the action, I created new columns in the service entries table. The client expected to see the fix on the website, but the screen read other tables, where the right columns already existed. I removed the columns and fixed the values where the screen reads them. **Lesson:** before changing structure, find out where the screen actually reads from, and prefer fixing data over adding structure to someone else's system.

## A new rule that changed validated data

A rule created to tag untagged entries also changed entries already checked. It now applies only to blank cases, and the check showed exactly the 33 cases. **Lesson:** every new rule comes with a "what else did this change" check.

## Duplicate tags

Some tags fired together because of a single word: "hospital", "therapy" inside "physiotherapy", "civil defense" with and without "kit". The client spotted it by looking at examples. **Lesson:** review tags with real examples side by side. Aggregate numbers hid the problem.

## Asking again about a settled decision

After applying a rule to service entries, I asked again whether it also applied to requests. It had already been approved. **Lesson:** an approved decision applies to every screen and table where the same data appears.
