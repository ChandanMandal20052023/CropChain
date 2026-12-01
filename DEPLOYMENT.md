# CropChain deployment

The Docker deployment runs the Django API and MySQL as separate Render
services. Netlify serves the static frontend. The existing `render.yaml`
remains available for the earlier native Render and SQLite setup; use
`render-docker.yaml` for Docker and MySQL.

## Run the full stack locally with Docker

Install Docker Desktop, open a terminal at the repository root, and run:

```powershell
docker compose up --build
```

The frontend is available at `http://localhost:8080`, the API at
`http://localhost:8000`, and MySQL data is persisted in the `mysql_data`
Docker volume. To stop the stack, press Ctrl+C and run `docker compose down`.
The local Compose file uses development-only fallback passwords; do not reuse
them outside local development.

## Deploy the Docker API and MySQL to Render

1. Push this repository to GitHub.
2. In Render, create a Blueprint and set its Blueprint file path to
   `render-docker.yaml`.
3. Render prompts for the CORS origin and public tracking URL. If you already
   have a Netlify URL, enter its exact origin (for example,
   `https://your-site.netlify.app`) and its full tracking page URL (for
   example, `https://your-site.netlify.app/pages/track.html`). If not, use a
   temporary placeholder and update both values after creating the Netlify
   site.
4. The Blueprint creates a Dockerized Django web service and a private MySQL
   service. It generates separate database and Django secrets. Both services
   must be in the same Render workspace and region; the database disk is
   mounted at `/var/lib/mysql`.
5. Wait for both services to become live. The API container waits for MySQL,
   applies Django migrations, collects static files, and starts Gunicorn.
   Check the API health endpoint at
   `https://<backend-service>.onrender.com/api/v1/openapi.yaml`.

Render persistent disks require a paid service. The MySQL disk is attached to
one service instance, so do not scale the MySQL service horizontally. Render
recommends regular MySQL logical backups (such as `mysqldump`) for recovery;
do not use a disk snapshot to restore a custom MySQL database.

## Deploy the frontend to Netlify

1. Import this repository into Netlify. `netlify.toml` selects `frontend/` as
   the base and publishes the static site.
2. Add the Netlify environment variable `CROPCHAIN_API_BASE` with the Render
   API URL shown on the backend service page, followed by `/api/v1`, such as
   `https://<backend-service>.onrender.com/api/v1`.
3. Trigger a Netlify deploy. The build writes the configured API URL into the
   frontend runtime configuration.

The browser calls the public HTTPS API on Render. Django's
`CORS_ALLOWED_ORIGINS` must contain the exact Netlify site origin. After the
Netlify site is live, update `CORS_ALLOWED_ORIGINS` and
`CROPCHAIN_PUBLIC_TRACKING_URL` in the Render backend settings if you used
placeholders, then redeploy the API.
