# CropChain Frontend

The **CropChain** frontend is a lightweight, responsive web interface built using modern semantic HTML5, CSS3 design tokens, and vanilla ES6 JavaScript modules. It provides role-based operation dashboards and a public consumer product passport.

---

## 📁 Directory Structure

```
frontend/
├── assets/
│   ├── css/
│   │   └── styles.css          # Design system, CSS custom properties, and responsive layout
│   └── js/
│       ├── api.js              # Centralized API client & demo mode simulator
│       ├── app.js              # Global app controller and demo mode banner
│       ├── dashboard.js        # Operations dashboard controller (stats & batch management)
│       ├── login.js            # JWT authentication and session persistence
│       ├── signup.js           # Registration, account type selection, and session setup
│       └── track.js            # Public product passport verification logic
├── pages/
│   ├── dashboard.html          # Operations dashboard for farmers and logistics actors
│   ├── login.html              # Authenticated user sign-in portal
│   ├── signup.html             # Create an account with a supply-chain account type
│   └── track.html              # Public QR-accessible product passport page
├── index.html                  # Landing page and platform overview
└── README.md                   # Frontend documentation (this file)
```

---

## 🚀 Running the Frontend Locally

Because ES6 JavaScript modules require HTTP/HTTPS origin security (and cannot run directly over `file://`), run a simple static web server:

```bash
cd frontend

# Using Python's built-in HTTP server:
python -m http.server 8080
```

Open **`http://localhost:8080`** in your browser.

On Windows, you can also double-click [`start-frontend.bat`](start-frontend.bat)
to start the server. Keep its console window open while using CropChain, then
open **`http://127.0.0.1:8080/pages/signup.html`** or
**`http://localhost:8080/pages/login.html`** for the account pages; do not open
their HTML files directly from File Explorer (`file://`), because browsers block
the ES module scripts there. If you do open an auth page from File Explorer,
it redirects to the local HTTP URL automatically (the server must be running).

Login and registration also require the Django API to be running at
`http://127.0.0.1:8000`. Install backend dependencies with
`py -m pip install -r backend/requirements.txt`, then double-click
[`../backend/start-backend.bat`](../backend/start-backend.bat) to apply database
migrations, seed the personas, and start the API. Keep both server windows open while using login
and signup. If you prefer the command line, run `py manage.py migrate` and
`py manage.py runserver 127.0.0.1:8000` from the `backend/` directory.

For local dashboard demos, seed one verified account for each persona after
migrations with `py manage.py seed_personas` from `backend/`. The local login
page shows a persona picker that fills in the matching account. The default
shared password is `CropChainDemo!2026`; override it with
`py manage.py seed_personas --password "your-local-demo-password"`. These
accounts are only available when Django `DEBUG=True` and should never be seeded
in production.

---

## ⚙️ Configuration & Backend Integration

In [`assets/js/api.js`](assets/js/api.js), configure the connection parameters:

```javascript
export const CONFIG = {
  // Target URL for Django REST API
  API_BASE: 'http://127.0.0.1:8000/api/v1',
  
  // Set to false to connect directly to the running Django backend:
  DEMO_MODE: false
};
```

- **Live Mode (default)**: Communicates with Django at `http://127.0.0.1:8000/api/v1/`, sending JWT `Bearer` tokens in the `Authorization` header.
- **Demo Mode (opt-in)**: Set `window.CROPCHAIN_DEMO_MODE = true` before the module script to use simulated data and mock authentication.
- Override the API host by setting `window.CROPCHAIN_API_BASE` before the module script. Add that frontend origin to `CORS_ALLOWED_ORIGINS` in the backend environment.

### Sample Demo Track Code
- **`CC-2026-00123`**: Preloaded sample Basmati Rice batch with complete verified timeline from Punjab farm to retail supermarket.
