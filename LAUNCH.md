# Launch checklist

What's built, and what needs a person with accounts and a credit card.

## Done in the code

- Accounts: sign up, sign in, password reset by emailed code, change password,
  sign out everywhere on password change, delete account (removes all data).
- Every row belongs to a user; one user can't see or touch another's data.
- Bring your own Anthropic key: kept in the device keychain (browser storage
  on web), sent per request, never stored by the server. The server key is off
  unless `ALLOW_SERVER_KEY=true`.
- Consent to send project data to Anthropic, asked before any AI call and
  revocable in Settings (Apple's guideline 5.1.2(i) asks for this).
- Privacy policy and terms at `<api>/privacy` and `<api>/terms`.
- Rate limits on sign-in, sign-up, password reset and AI calls.
- RSS fetching refuses private addresses and oversized responses.
- Error reporting to Sentry when `SENTRY_DSN` is set, with headers and bodies
  stripped.
- Docker image, Render Blueprint, EAS build profiles, icons and splash.
- Backend tests, end-to-end run of the web build, both in CI.

## You need to do

1. **Read the legal pages.** `backend/legal/privacy.md` and `terms.md` are a
   plain, honest starting point, not legal advice. Have someone qualified read
   them, especially if you'll have users in the UK or EU. Set `CONTACT_EMAIL`.
2. **Pick hosting.** `render.yaml` sets up the API, PostgreSQL and the web app
   on Render. Check its plan names against Render's current pricing. Free
   web services sleep when idle, which drops live updates and makes the first
   request slow; use a paid plan for anything you show people.
3. **Wire the two halves together.** After the first deploy, set
   `EXPO_PUBLIC_API_URL` on the web service to the API's address, and
   `CORS_ORIGINS` on the API to the web app's address. Redeploy both.
4. **Email.** Password reset needs SMTP (`SMTP_HOST` and friends). Any provider
   works: Postmark, Resend, SES, Mailgun. Without it, codes only reach the logs.
5. **Sentry** (optional). Create a project and set `SENTRY_DSN`.
6. **Wikipedia.** Set `WIKIPEDIA_USER_AGENT` to include a contact address, as
   their API policy asks.
7. **App stores.**
   - The bundle ID is `com.goodscroll.app` on both platforms (`app/app.json`).
     Change it now if you want another; it can't change after the first
     store upload.
   - Apple Developer Program and Google Play Console accounts.
   - `npx eas-cli login`, then `npx eas-cli build --profile preview` for test
     builds. Set the API address in `app/eas.json` first.
   - Store listings: screenshots, description, privacy policy URL, and the
     data-safety / privacy-label forms (email, user content sent to Anthropic,
     crash data if Sentry is on).
   - The icon in `app/assets` is a placeholder made from the app's font.
8. **Backups.** Turn on automated backups for the database.

## Known limits

- **One API process.** Live updates and rate limits are held in memory, so run
  a single instance. To scale out, move events onto PostgreSQL
  `LISTEN/NOTIFY` (or Redis) and rate limits into the database.
- **Background jobs run in the API process.** If the API restarts while
  Claude is writing questions, that project is marked as failed on startup and
  the user taps Retry. A document being written at the time is simply lost;
  the user taps "Write it up" again.
- **Refusal fallbacks.** On Claude 5-family models the API asks Anthropic to
  retry a refused request on a fallback model (`fallbacks: "default"`). Remove
  that in `backend/services/llm.py` if you'd rather surface refusals.
