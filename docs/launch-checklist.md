# Launch checklist

What's done in code, and what needs you, before Personal AI Agent goes to real users.

## Done in the code (Phase 5)

- Rate limits per client IP on sign-in, registration, token refresh, password change, WhatsApp codes, test alerts, data export and account deletion (`app/core/ratelimit.py`). This is on top of the per-account password lockout.
- Security headers on every response, a request ID on every response and log line, and access logs without query strings.
- Unhandled errors return a generic message with the request ID; details go only to the server log.
- The API and worker refuse to start in `staging` or `production` with laptop settings: example or short keys, dev sign-in on, wildcard CORS, http redirect or model URLs, or rate limits off (`Settings.production_problems`).
- Account controls: change password, sign out of all devices, email a JSON export (secrets excluded), and delete the account. Deletion revokes Google access and removes all data.
- Release builds of the app refuse a non-HTTPS API address.
- Accessibility: roles and labels on every touchable and input, 44-point touch targets on text links, and no text below 12 points outside the tab bar.
- EAS build profiles (`eas.json` in personal-ai-agent-mobile): development, preview (APK) and production (app bundle, auto-incremented version).
- Unneeded Android biometric permissions are blocked.
- CI audits Python and npm dependencies.

- Production deployment for one server (`deploy/`, guide in `docs/deploy.md`): Caddy with automatic HTTPS, migrations before start, a least-privilege database role, nightly backups, and scripts to update and restore. Tested end to end with Docker.

## Needs you

**Hosting and secrets**

- [ ] Rent a server and point a domain at it, then follow `docs/deploy.md`. PostgreSQL, HTTPS and nightly backups are included.
- [ ] Copy `deploy/backups` off the server (for example with rclone) and test a restore.
- [ ] Run several API processes? Each keeps its own rate-limit counts, so also add limits at the proxy.
- [ ] Run `deploy/scripts/init-env.sh` (random keys and passwords) and save `deploy/.env.production` in your password manager.
- [ ] Use a real SMTP provider with SPF, DKIM and DMARC set up for your sending domain.

**Google**

- [ ] Put the OAuth consent screen into production and add your privacy policy and homepage URLs.
- [ ] Gmail scopes (`gmail.readonly`, `gmail.compose`) are restricted. Google requires app verification and an annual third-party security assessment (CASA) before the general public can connect Gmail. Until then, only test users can connect (up to 100).
- [ ] Calendar (`calendar.events.readonly`) is a sensitive scope and needs verification.
- [ ] Add the release signing certificate's SHA-1 to the Android OAuth client.

**App stores**

- [ ] Replace the placeholder API URLs in personal-ai-agent-mobile's `eas.json` (`*.personal-ai-agent.example`).
- [ ] Set `EXPO_PUBLIC_GOOGLE_WEB_CLIENT_ID` as an EAS environment variable.
- [ ] `npx eas-cli@latest build --profile production --platform android`, then submit to the internal testing track.
- [ ] Play Console: fill in the Data safety form from `docs/privacy-policy.md`, add the account deletion URL, and set the content rating.
- [ ] App Store (if you ship iOS): privacy nutrition labels, and Sign in with Apple. Apple requires it when an app offers Google sign-in.

**Policy**

- [ ] Finish and publish `docs/privacy-policy.md`, after review, and link it in the app and the store listings.
- [ ] Terms of use.
- [ ] WhatsApp: Meta business verification and approved templates (see README).
- [ ] If you enable an AI model provider, check its data retention terms and name it in the privacy policy.

**Before launch day**

- [ ] Monitor error rates and worker job failures (`worker_job_failed` logs) and alert on them.
- [ ] Do a final security review of the deployed configuration.
