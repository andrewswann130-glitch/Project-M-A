# Client-ready checklist

Written before the work began (2026-11-04, branch `client-ready`) and updated as each phase finished. **"Verified" means
checked by an automated test or a local synthetic run. Nothing here has been verified on a deployed server**, so
Tieout isn't client-ready until the last section is done.

Reference products read for this: TaxDome's invite-and-onboard guide (email invite, client activates by choosing a
password, read-only staff view of the portal, client help pages), Clinked's feature list (version control, activity
stream, per-user permissions, two-factor), Jobber's client hub (a single place for requests and approvals; its page
doesn't describe how clients get in). OWASP cheat sheets: Authentication, Forgot Password, File Upload.

## Before this work

| Area | State |
|---|---|
| Default-deny routes, owner isolation, CSRF, NDA upload gate, explicit releases, redaction, watermarks, activity log | Already implemented and verified |
| Upload checks (type by first bytes, size, random names, outside any served folder), duplicate refusal, version history | Already implemented and verified |
| Staff invitation with hashed one-time token | Implemented but incomplete: the outbox stored the raw link; existing accounts couldn't accept |
| Startup refusal for unsafe real-client settings, backup and restore commands | Implemented but incomplete: not tied to accounts or uploads; can't detect a missing disk |
| Sign-in throttling | Implemented but incomplete: in memory, and it trusted the first `X-Forwarded-For` value |
| Sign out | Implemented but incomplete: no expiry, no sign-out-everywhere |
| Owner home, documents, questions, reports | Implemented but incomplete: no onboarding, unread state, upload progress or processing status |
| Inquiry admin | Implemented but incomplete: a shared Basic-auth password |
| Email | Implemented but incomplete: an outbox table; nothing can be delivered |
| Registration, email verification, password reset and change, profile, MFA, staff account management, staff hub, help pages | Missing |
| Staging configuration, storage marker, restore proof | Missing |
| SMTP provider, mail domain, persistent disk, off-server backups, approved NDA and terms, approved privacy wording | Dependent on external configuration |
