# Protected, free TonneTrace deployment

## What is deployed

One Render **free** Docker web service serves the compiled React app and FastAPI
API on the same HTTPS origin. It deploys `main` only. No paid database, disk or
second service is provisioned. Automatic deploys are off.

The Docker build installs Linux OpenMP support, builds the frontend and trains
the demo model ahead of startup. It copies only application code and the named
public sample data. Local `.env`, uploaded files, SQLite databases and credentials
are excluded. The process runs as a non-root user with one worker.

## Access protection

- Production runs `app.deploy:app`, never the unprotected development entry point.
- `TONNETRACE_AUTH_USER` defaults to `owner`.
- `TONNETRACE_AUTH_PASSWORD` is generated randomly by the Render Blueprint.
  Retrieve it privately from the service's Environment settings.
- The browser prompts for these credentials before showing any page. The same
  gate protects uploads, analysis, PDFs, AI, docs and frontend assets.
- A missing password or one shorter than 16 characters prevents startup.
- Use only the Render HTTPS URL. Never share credentials in a URL or commit them.
- All authenticated responses are marked `Cache-Control: no-store`; cross-site
  browser write requests are rejected. Only `/healthz` is public and contains
  no plant data.
- This is a shared-password gate for one trusted group, **not** per-user identity,
  isolated tenants, SSO, account recovery or a durable production security model.
  Everyone with the access password can access shared plant sessions.
- The in-app local profile remains a device-only display preference. To clear
  cached HTTP Basic credentials, close the browser session or use a private window.
  Rotate the service password to revoke access for all sessions.

## Provision on Render

1. Connect the Render account and choose the intended workspace.
2. Create a Blueprint from
   [this repository](https://github.com/codebanditssss/carbontrace), branch `main`.
3. Use the root `render.yaml`; confirm the plan is **Free** before creating it.
4. Wait for the image build and health check, then open the HTTPS service URL.
5. Retrieve the generated access password privately from Environment settings.
6. Verify anonymous `/` and `/api/health` requests return 401; `/healthz` returns 200.
7. Sign in, load the sample plant, open Report and download the real PDF.

Optional: set `GMI_CLOUD_API_KEY` in Render's secret Environment settings.
Do not upload the local `.env` or use a `VITE_*` secret. The app works offline if
the key is absent, expired, or the provider is unavailable.

## Free-tier limits and cost boundary

Render's free web service has 512 MB RAM and 0.1 CPU. It sleeps after 15 minutes
without inbound traffic, with a cold-start delay on the next visit.
Uploaded files, SQLite data and saved scenarios disappear on sleep, restart or
redeploy. Download your PDFs and retain your source CSV separately.

Build minutes, bandwidth and free instance hours share workspace quotas. A
free instance plan alone does not guarantee no workspace overage charges if a
payment method is already attached. Keep spending limits at zero where available
and do not approve overage upgrades or paid services. This setup creates no paid
resources.

Local fresh-process checks covered protected frontend, demo analysis, SHAP, PDF
and a seven-day CSV trained live, with a 195.1 MiB peak on macOS. This is not a
Linux-container measurement or a guarantee for arbitrary large CSVs or concurrent
users.

## Live verification — 17 December 2026

Deployed at [tonnetrace.onrender.com](https://tonnetrace.onrender.com) on the free
plan. The protected runtime build is commit
[`c72a717`](https://github.com/codebanditssss/carbontrace/commit/c72a717abde04ade125cbd8a1d36321e312eb0f9).

- Full local suite: 212 backend tests passed; frontend build passed.
- Anonymous frontend and API: 401. Public minimal health probe: 200.
- Authenticated frontend and compiled assets: 200.
- Hosted demo upload, analysis, SHAP, saved simulation, consumption PDF and
  passport PDF: passed.
- Hosted seven-day CSV upload/live training and offline copilot: passed.
- Authenticated HTTP workflow verification completed in 9.6 seconds.
- Hosted browser sample-to-report navigation rendered report controls and graphs,
  with no horizontal overflow at the available 869 px pane width and no runtime
  errors. A hidden pane prevented a fresh screenshot/native visual review.

The GMI key is not installed on Render. Cloud chat uses the offline engine until
a working key is added privately to the service's Environment settings.
Do not treat the device-local profile as a separate user account.

References: [Render free services](https://render.com/docs/free),
[Blueprint reference](https://render.com/docs/blueprint-spec).
