# MerryCircle: administrator workflow
Help people arrive safely and understand what happens next.

This guide is for the person operating the pilot. A happy path means the action succeeds. An unhappy path explains what to check when it cannot. All payment amounts and organizer reviews remain demonstrations, even when the hosted environment is called production.

## 1. Enter administration and understand your role
FLOW: Assigned admin account | Separate sign-in | Review the overview | Choose a task

An ordinary MerryCircle account can attend and host, but cannot become an administrator through the app. The operator must explicitly grant admin access to an existing account. Use the separate administration sign-in at /admin/login. The developer contact email is not a default admin login.

HAPPY PATH: Sign in with your assigned account. Open Overview. Check the date range and whether demo activity is included. Choose Host reviews, Reports, Events, Users, Bookings, Revenue, Audit history or Operations. On a phone, use the labelled menu; the same permissions apply.

The admin app has its own login session. Opening the user app does not automatically give administrative access. Sign out when finished, especially on a shared device. Current admin sessions have a maximum lifetime of eight hours and expire after thirty minutes of inactivity.

IF SOMETHING GOES WRONG:
- Wrong password or expired session: sign in again. For forgotten passwords, use the operator-assisted recovery process; no automatic email is sent.
- A normal user opens the admin address: administrative data and actions are denied. Opening a hidden route is not a permission grant.
- Your account is suspended: administrative access is blocked; another authorized operator must handle the situation.
- The backend is waking on free hosting: wait, reload and check the current state before repeating an action.
- The overview looks surprising: confirm the date and demo/tester filters before drawing conclusions. Counts come from stored activity; they are not decoration.

An administrator is a platform operator, not automatically the organizer of every event. Event-management permission and administrative inspection are distinct.

---
## 2. Review an organizer fairly
FLOW: Open pending review | Read the submitted profile | Decide with a reason | Host is notified

Open Host reviews and choose a pending submission. Read the submitted profile details. This prototype does not perform legal identity checks, collect government documents or verify email ownership. Keep the label Demo verification clear.

HAPPY PATH: Approve the review with a meaningful reason. The host sees the decision in their inbox/profile and can publish a public event when all other event rules are met. Approval does not automatically publish their draft. A reason and the acting admin are recorded in audit history.

IF SOMETHING GOES WRONG:
- Information is unclear: reject with an understandable reason and explain what needs correcting. The host can update and resubmit where allowed.
- Another admin already decided: refresh and read the recorded decision. Do not force the same pending submission through a second decision.
- The network drops after confirmation: check the review status before retrying. A repeated retry of the same action must not create another decision.
- An approved organizer later breaks the rules: use the appropriate moderation action. Approval is not a guarantee that an event is safe or suitable.
- A host asks why an unlisted/invite-only event behaves differently: explain that public review and event visibility are separate rules. Do not change visibility or permissions silently.

Keep review reasons factual and useful. Do not ask testers to submit identity documents to this prototype.

---
## 3. Handle reports, events and account problems
FLOW: Read the report | Inspect only what is needed | Act with a reason | Record the outcome

Open Reports, read the concern and inspect the relevant event or account. Private event inspection is recorded in audit history. Resolve a report with a written outcome. Resolving a report and suspending an event/account are separate actions; do not assume one automatically does the other.

HAPPY PATH: If restrictions are needed, suspend the relevant event or user with a reason. Review the result and related activity. A user suspension revokes their sessions; affected activity is blocked. When it is appropriate to restore access, choose Restore and provide the reason.

IF SOMETHING GOES WRONG:
- You chose the wrong record: cancel before confirming. Check the person's/event's details, not only its name.
- You try to suspend yourself: the system refuses. Another administrator must handle moderation of your account.
- Existing confirmed guests are affected: they receive a general access-change update. Suspension is not the same as event cancellation and does not automatically promise a refund. Coordinate the next step with the organizer/operator.
- A temporary booking hold existed at suspension: it is invalidated and must not return when access is restored.
- The event was already cancelled or a hold expired: restoration does not reverse that state. Explain the current options rather than promising restoration of a seat.
- The report is urgent: this app is not an emergency service. Use the appropriate real-world help and operator process; the prototype does not contact emergency services.

Privacy boundary: admins can inspect authorized operational details, including an audited private venue inspection. They cannot browse private gift-recipient pairings, user passwords or raw session tokens through the admin app. Hosts also cannot browse every pairing. Investigate gift difficulties through status and practical coordination, not by revealing everyone's match.

---
## 4. Check bookings, money, failures and the history
FLOW: Check current state | Read the evidence | Coordinate a safe next step | Sign out

Open Bookings to inspect the selected booking, its hold/confirmation/cancellation state and simulated payment/refund status. Open Revenue or Overview to read totals. These figures count records created during your chosen date range; they are not a bank statement. Demo filters matter when friends and synthetic accounts share the same database.

HAPPY PATH: A host cancels or an eligible guest cancels; the existing business process records the simulated refund once. Verify the result in the booking record and totals. The admin does not charge a card or move real funds. Use Audit history to see who took an administrative action and why.

Open Operations for failed inbox jobs. The page shows safe job information, not private message contents. A developer/operator investigates the server logs and connection settings. There is no general manual retry button promised by this prototype; fixes and controlled recovery belong to the operator workflow.

IF SOMETHING GOES WRONG:
- A tester says payment was taken: explain that this pilot has demo checkout only. Check which site/provider they actually used; do not invent a real refund.
- The same cancellation is retried: verify the existing refund, not a second payout.
- An inbox notice is missing: check Operations and whether the backend is asleep. Jobs survive in PostgreSQL, but free hosting delays delivery while asleep. Do not promise instant email or SMS.
- Numbers look inconsistent: check filters, booking status and whether the event has ended before escalating a suspected bug.
- You see an error: production screens show safe messages. Give the developer the time, page and action; server logs retain request references. In local development, a visible support ID can be copied.

Do not share database credentials, recovery codes, passwords, private directions or gift results in bug reports. For a new bug, record the expected result, actual result, steps and a privacy-safe screenshot. Finish by signing out. Do not use demo reset to remove real testers' activity.
