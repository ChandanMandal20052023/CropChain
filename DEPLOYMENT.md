# CropChain deployment

The repository is configured for a static Netlify frontend and a Django API on
Render. Deploy the Render service first, then configure Netlify with its URL.

## Render API

1. Push this repository to a Git provider and create a Render Blueprint from
   `render.yaml`.
2. The Blueprint runs Django migrations at startup and serves the API with
   Gunicorn. Keep `FABRIC_MODE=disabled` unless a reachable Fabric gateway is
   available.
3. Attach the persistent disk configured in `render.yaml`. Render persistent
   disks require a paid service. The database is stored at
   `/var/data/db.sqlite3`; uploaded certificate files go to
   `/var/data/private_media`.
4. After deploying the frontend, set Render's `CORS_ALLOWED_ORIGINS` to the
   exact Netlify site origin, for example `https://your-site.netlify.app`.
   If using a custom domain, include that origin too. Redeploy the API after
   changing environment variables.

## Netlify frontend

1. Import the same repository into Netlify. `netlify.toml` selects
   `frontend/` as the base and publishes its static files.
2. Set the Netlify environment variable `CROPCHAIN_API_BASE` to the Render API
   URL followed by `/api/v1`, for example
   `https://cropchain-api.onrender.com/api/v1`.
3. Trigger a deploy. The build writes that URL into the frontend runtime
   configuration used by every page.

## SQLite recommendation

For a demo or low-traffic single-instance deployment, keep SQLite on the
Render persistent disk as configured. The disk survives service restarts and
deploys, but it is attached to one service instance and does not support
horizontal scaling. Back up the database and uploaded files regularly. For
multiple instances, higher write concurrency, or production-critical data,
use a managed PostgreSQL database instead; SQLite cannot be shared safely
between scaled instances. Netlify is only hosting the static frontend and
cannot host a persistent SQLite database.
