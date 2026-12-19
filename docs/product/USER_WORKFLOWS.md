# User workflows

Plain-language guides with happy and unhappy paths: [users and organizers](../workflows/USERS_AND_ORGANIZERS.md), [administrators](../workflows/ADMINISTRATORS.md). Printable versions are in [output/pdf](../../output/pdf). Hosting setup has its own [step-by-step guide](../HOSTING_RENDER_VERCEL.md).

Guest: browse anonymously → inspect greeting, venue summary, price and gifts → sign in with safe return path → redeem invitation if needed → review → book → fake checkout if priced → optional gifting → pass → arrive.

Host: profile → optional organization → demo review → theme → essentials → schedule → venue → seats/pricing → visibility → gifting → review/publish → share → manage → draw → check-in.

Admin: separate sign-in → review queue → decision with reason → reports/moderation → aggregate metrics → audit/failed jobs.

All pending states preserve context. Lost responses retry with the same idempotency key. Browser back restores values/focus/scroll. Completed draws and cancellation cannot be undone by navigation.

![Journeys](../architecture/images/10-journeys.png)
