# VEZDOM car rentals

Public catalog: `/ru/car-rental`, `/en/car-rental`, `/me/car-rental`.
Company login/registration: `/{lang}/car-rental/company`.
Manager office: `/_office/rentals`, using the existing office session.

Companies register with their own username and password (minimum 12 characters),
contact, city and descriptions in RU/EN/ME. Managers approve a company before any
of its inventory or logos becomes public. Passwords use salted scrypt; company
sessions last eight hours and are isolated from client and manager sessions.
Company members sharing a login can manage only their own inventory and bookings.
Registration currently requires manager approval; password recovery is through
the VEZDOM administrator, not an automated recovery flow.

Upload a logo and car photographs as JPEG/PNG/WebP, up to 5 MB each, up to 12 per
car. The server validates image bytes, strips metadata, and re-encodes JPEGs.
Only approved company logos and photos of active cars can be read publicly.
Draft images require company ownership or manager access. Uploaded images are
intended for publication; do not upload passports, licenses or banking data.

Each car has multilingual descriptions, a daily EUR rate and a publication toggle.
The UI shows the daily rate and calculates the base total. No money is collected.
Deposits, insurance, handover times and extras require separate agreement with
the company. A stale price is rejected and must be reviewed before booking.

Dates are calendar days in Europe/Podgorica, using half-open [pickup, return)
intervals: a return day can start the next rental. Duration is 1–365 days.
Companies must enter external orders and maintenance using Block dates. This is
not an integration with external booking platforms and cannot know unentered orders.

A booking atomically holds its dates for exactly 1,800 seconds, including outside
working hours. This is not a confirmed booking. The company confirms or declines
in its dashboard or via Telegram. An expired hold cannot be confirmed. Expiration
runs in the outbox and on reads/writes, and overlap queries ignore expired holds.
SQLite BEGIN IMMEDIATE serializes overlapping requests. Mutation keys make
retried submissions idempotent. Price, total and customer consent are snapshotted.
Customers can cancel pending holds themselves. Confirmed cancellations require
the company/manager; both can cancel confirmed reservations in their dashboard.
There are no payments, automatic refunds or commission charges in this module.

Customers see statuses in My requests in the same browser. Signing in with
Telegram/email claims that browser's anonymous bookings and enables another
device with that identity. Public availability contains dates/status only, never
customer contacts. Company dashboards receive contacts only for their own bookings.

Telegram uses the existing `@vezdo_help_bot`, not a new poller. The company dashboard
generates a single-use 10-minute deep link. Open it in a private chat and press
Start. Only that linked Telegram user can accept or decline this company's orders.
Reconnect from the company dashboard to replace the linked account. All company
staff can also use the company dashboard. Group chat approvals are not supported.
Notifications use the selected company language; client notices use booking
language. Plain text and localized buttons prevent HTML injection. A durable
outbox retries notifications; a Telegram timeout can duplicate a notice, but cannot
duplicate a booking. The website is the source of truth even if Telegram is offline.

The bot forwards signed, time-limited requests to `/api/rentals/telegram` using
the existing shared bot token. The server verifies the signature, Telegram user,
company ownership and current booking state. No public browser receives bot secrets.
All existing unrelated bot handlers must be preserved when installing the bridge.

Automated tests cover tenant isolation, CSRF, image validation/private drafts,
atomic concurrent booking, adjacent dates, idempotency, one-use Telegram linking,
callback signatures, wrong-user callbacks, confirmation, expiration and account
claiming. Browser tests use explicitly marked local fixtures only. Do not deploy
the fixture server/database or publish invented companies, cars or prices.
