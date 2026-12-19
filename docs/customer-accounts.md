# Customer accounts and role navigation

Client account: `/{ru|en|me}/requests` (services and car bookings together).
Provider workspace: `/{ru|en|me}/provider`.
Rental company dashboard: `/{ru|en|me}/car-rental/company`.
Manager sign-in: `/_office/sign-in`; manager workspace: `/_office`.
Private customer registry: `/_office/customers`.
Rental administration: `/_office/rentals`.

Every public header has a visible My account button. `/api/cabinets` derives
available roles from server-validated sessions. Company/provider/admin choices
are not rendered for a normal customer. Multiple authenticated roles can switch
using the adjacent menu. Hiding a link is not authorization: all protected APIs
continue to require the corresponding owner/company/manager session.
Company registration is available at its direct URL for onboarding; it is not
advertised as a company dashboard button to ordinary clients.

Customers receive stable `VZ-C000001`-style numbers. A browser's initial number
survives its first verified Telegram/email sign-in. On another device, signing
into that same verified identity returns the existing customer number/history.
An anonymous browser is not a permanent authentication credential. After logout
or cookie expiration, sign in again to recover the established account.

Matching names, email text, phone numbers or contact handles in forms never
merge customers. Only a verified login can claim this browser's anonymous
requests, while switching between signed-in users never transfers their data.
If an established account claims another guest browser's history, its original
number remains canonical and the guest number is retained as a private alias.
Migration uses existing ownership records; unowned historical requests are not
guessed into an account using contact strings.

Service requests and rentals link to the same customer record. Managers can
search the registry and see submitted contacts and original request fields,
dates, statuses, photos through the existing authorized photo endpoint and
rental history. Original request data is preserved when a customer edits their
preferred profile details. Providers do not gain access to the customer registry;
companies continue to receive only their own bookings. Customer numbers are
references, never passwords or a public lookup key.

Customers may edit their own preferred name/contact/city only after verified
sign-in. Reminder consent is separate, defaults off, is reversible and has an
audit trail. This consent is not marketing consent. No reminders, promotional
messages or bulk mail are sent automatically by this change. Existing order
status notifications retain their existing behavior. Future reminder delivery
must check current consent and authorized/verified delivery channels.

Tests cover stable numbers across service/rental requests and devices, anonymous
claiming, non-merging contacts, account-switch isolation, CRM access controls,
role capabilities, consent withdrawal/audit and preserving edited preferences
when backfilling or reopening storage.
