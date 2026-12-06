# VEZDOM request workflow

Private administration is at `/_office` (404 for unauthenticated visitors), with a
separate sign-in at `/_office/sign-in`. Neither is in navigation or the sitemap.
Noindex/no-store headers also apply to private pages and APIs. Hiding a URL is not
the access control: every request, image and chat is checked on the server.

The shared manager password is stored as a salted scrypt hash outside the web
directory, by default alongside the request database in `manager-credentials.json`.
Sessions are random, hashed in SQLite, HttpOnly/Secure/SameSite=Strict, eight hours.
The shared login controls service requests only; it cannot edit legacy site settings.
For rotation, run `python scripts/reset_workflow_admin.py` from the deployed project
and restore file ownership if rotating as root. Do not commit credentials.

Providers sign in with Telegram or configured email, submit a profile and wait for
manager approval. Requests are made available only after manager review; photos
have a separate approval. Before contact release, the explicit contact field is
absent and common contact strings in descriptions are masked. Manual review of
descriptions and images remains necessary: automated contact detection cannot
recognize every obfuscated number, account name or contact embedded in an image.

The process is: provider interest → manager quote → provider confirms scope, price,
visit and commission → customer confirms the quote version and contact-sharing
consent → manager releases contacts → provider starts work → provider reports
completion → manager confirms. A provider can request withdrawal; only a manager
approves it. A declined withdrawal restores the preceding stage. Quote revisions
invalidate approvals; after contact release the quote is locked. EUR values use
integer cents; rates use basis points and commissions round half up to cents.
There is no default commission. The agreement ledger records the terms accepted
by the customer; it is not an invoice or an instruction to charge a cancelled job.

Chats are per request/provider and accessible only to participants and managers.
Managers joining add a visible system notice. Common contact strings before release
are held for review. Managers cannot approve such contact messages until release.
Messages are rendered as text, not HTML. Changes are idempotent and version checked.
In-app history is durable. Telegram notices are additional, queued delivery; delivery
is at least once, so a Telegram timeout can produce a duplicate notice, not a
duplicate request or commission record. No public visitor has access to the database.

Email is disabled until SMTP is configured. Required settings:
`ESTATE_SMTP_HOST`, `ESTATE_SMTP_PORT` (587 STARTTLS or 465 TLS),
`ESTATE_SMTP_FROM`, `ESTATE_SMTP_USER`, `ESTATE_SMTP_PASSWORD`.
Email codes are one-use, ten-minute, browser-bound, limited to six attempts;
codes are not returned by an API or logged. A newly registered email can explicitly
link to the signed-in Telegram account. An already registered separate email
identity is not silently merged into another account. Real delivery must be tested
after sender/domain verification; local SMTP tests alone do not verify delivery.

Production email was verified on 2026-12-05: Resend SMTP on port 587 with STARTTLS,
sender/contact `info@vezdom.com`. Port 465 is not reachable from this host.
Incoming MX is `receive-euw1.forge.rmta.net` (priority 10); read incoming mail
in the Resend Inbox dashboard. A real code arrived in this inbox, authenticated
the test session, and was rejected on reuse. The test created no customer request.
Keep SMTP credentials only in the server environment file, readable by the service
group and not by other users; never put API keys in the repository or frontend.

Google Sheets synchronization is a later phase. The database agreement ledger is
the current source of truth; no external spreadsheet or financial record is created.
