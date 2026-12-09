# End-to-end run

`run.mjs` drives the web build of the app with Playwright through every main
flow: sign up, key and consent, interests, first project, answering two rounds,
completion and the document, saving, notes, context editing, more questions, a
learning project's explainer, RSS, swiping, password change, sign out and in,
password reset and account deletion. Screenshots of each step land in
`e2e/screenshots/`.

It runs against a backend with `GOODSCROLL_FAKE_LLM=1`, so no tokens are spent
and answers are predictable.

```bash
# 1. Backend, with canned AI answers and local RSS allowed
GOODSCROLL_FAKE_LLM=1 ALLOW_PRIVATE_FEED_HOSTS=1 .venv/bin/uvicorn backend.main:app > api.log 2>&1 &

# 2. Web build, and a server for it (also serves a fixture RSS feed)
(cd app && EXPO_PUBLIC_API_URL=http://127.0.0.1:8000 npx expo export --platform web --output-dir dist)
node e2e/serve.mjs app/dist 8081 &

# 3. Playwright (once: cd e2e && npm install && npx playwright install chromium)
API_LOG=api.log node e2e/run.mjs
```

`API_LOG` lets the run read the password reset code from the API's log (no SMTP
in tests). Without it, the reset step is skipped.
